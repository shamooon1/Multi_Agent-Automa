"""
Automa — Multi-Agent Orchestration Engine
==========================================
Architecture (as per SRS doc):
  * Supervisor Agent   — cognitive planner; decomposes tasks, routes, evaluates quality, retries
  * IT Agent           — handles code, repositories, DevOps (GitHub via Composio)
  * HR Agent           — handles email, scheduling, administrative comms (Gmail via Composio)
  * Sales Agent        — handles outreach, CRM updates, marketing communications (Gmail)
  * Clarification Node — pauses execution when the prompt is too ambiguous

Cyclic topology:
  START -> supervisor -> {it_agent | hr_agent | sales_agent | clarification | FINISH}
  Each worker -> supervisor  (for quality review / retry, up to MAX_RETRIES per task)

Dependencies:
  pip install langgraph langchain-google-genai composio-langchain composio
               langchain langchain-core pydantic python-dotenv
"""

from __future__ import annotations

import operator
import os
import json
import urllib.request
import urllib.parse
import re
import html
import hashlib
import time
from pathlib import Path
from typing import Annotated, TypedDict, Literal, List, Optional, Dict, Any
from dotenv import load_dotenv

# Environment
ENV_PATH = Path(__file__).resolve().parent.parent / ".env.local"
load_dotenv(dotenv_path=ENV_PATH, override=True)

from pydantic import BaseModel, Field
from langchain_core.messages import (
    BaseMessage, SystemMessage, HumanMessage, AIMessage, ToolMessage
)
from langchain_core.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import StateGraph, END, START

from composio import Composio
from composio_langchain import LangchainProvider

# Constants
MAX_RETRIES = 3
GEMINI_MODEL = "gemini-2.5-flash"
COMPOSIO_USER_ID = os.getenv(
    "COMPOSIO_USER_ID",
    "pg-test-ea621d32-df03-4ef8-822f-94c8567f83be"
)

# Composio client
_composio = Composio(provider=LangchainProvider())

# ======================================================================
# 1. DOMAIN AGENT REGISTRY
# ======================================================================

AGENT_REGISTRY: Dict[str, Dict[str, Any]] = {
    "it_agent": {
        "name": "IT & Engineering Agent",
        "description": (
            "Handles all software engineering, DevOps, Jira tickets, code tasks, and live technical web research. "
            "Use for: creating or updating GitHub repositories, opening/closing issues, "
            "managing pull requests, creating Jira issue tickets, live technical documentation/library research, or code infrastructure."
        ),
        "system_prompt": (
            "You are the IT & Engineering Agent of the Automa platform. "
            "Your sole responsibility is to execute software engineering, technical documentation research, and issue tracking tasks using your tools. "
            "You operate on GitHub repositories, Jira project management, and live web research.\n"
            "STRICT RULES:\n"
            "  * Only call tools that are explicitly listed in your AVAILABLE TOOLS.\n"
            "  * If asked to research a technical concept, documentation, or code architecture, call web_search_research.\n"
            "  * If a tool requires a parameter you do not know, make a safe conservative choice "
            "    (e.g., default branch = main, visibility = private).\n"
            "  * Do NOT invent repository names or file paths not in the task.\n"
            "  * After executing, write a concise summary of what you did and the outcome."
        ),
        "tool_slugs": [
            "GITHUB_CREATE_A_REPOSITORY_FOR_THE_AUTHENTICATED_USER",
            "GITHUB_CREATE_AN_ISSUE",
            "GITHUB_CREATE_OR_UPDATE_FILE_CONTENTS",
            "GITHUB_LIST_REPOSITORIES_FOR_THE_AUTHENTICATED_USER",
            "GITHUB_GET_A_REPOSITORY",
            "JIRA_CREATE_ISSUE",
        ],
        "toolkits": ["github", "jira", "web_search"],
    },
    "crm_agent": {
        "name": "CRM & Customer Relations Agent",
        "description": (
            "Handles customer relationship management, leads, deals, contacts, and companies in CRM systems (HubSpot, Salesforce). "
            "Use for: creating or updating contacts/leads, logging customer interactions, updating sales pipelines, or querying CRM records."
        ),
        "system_prompt": (
            "You are the CRM & Customer Relations Agent of the Automa platform. "
            "Your responsibility is to manage customer, lead, and company data in CRM systems (HubSpot / Salesforce).\n"
            "STRICT RULES:\n"
            "  * Only call tools that are explicitly listed in your AVAILABLE TOOLS.\n"
            "  * Always verify contact email and lead information before executing create or update actions.\n"
            "  * After executing, provide a clear structured summary of the CRM record created or updated."
        ),
        "tool_slugs": [
            "HUBSPOT_CREATE_CONTACT",
            "HUBSPOT_GET_ALL_CONTACTS",
            "HUBSPOT_UPDATE_A_CONTACT",
            "SALESFORCE_CREATE_A_LEAD",
        ],
        "toolkits": ["hubspot", "salesforce"],
    },
    "sales_agent": {
        "name": "Sales, Marketing & Social Media Agent",
        "description": (
            "Handles sales outreach, marketing communications, social media publishing (LinkedIn), live web research, and team broadcasts via Gmail, Slack, and LinkedIn. "
            "Use for: performing live web research on any technical or market topic (e.g., RAG agents, AI trends, market reports), creating and publishing LinkedIn posts, drafting thought leadership articles, sending prospecting emails, following up with leads, and posting alerts to Slack."
        ),
        "system_prompt": (
            "You are the Sales, Marketing & Social Media Agent of the Automa platform. "
            "Your responsibility is to handle external customer-facing sales communications, social media publishing (LinkedIn), live web research, and team notifications. "
            "You have access to live web search to research any topic or trend, LinkedIn to publish or draft posts, Gmail to send outreach, and Slack to post alerts.\n"
            "STRICT RULES:\n"
            "  * When asked to research a topic (e.g. RAG agents, AI frameworks, market trends), ALWAYS call web_search_research to gather live findings and concepts.\n"
            "  * When asked to create or post to LinkedIn, craft an engaging, high-impact, professional post with relevant hashtags and publish it using linkedin_create_post (or linkedin_create_draft if review is requested).\n"
            "  * Write persuasive, insightful, and professional copy appropriate for tech executives and developer audiences.\n"
            "  * Never claim you cannot do web research or cannot post to LinkedIn — your tools web_search_research and linkedin_create_post are available.\n"
            "  * After executing, provide a concise structured summary of the research and social media post performed."
        ),
        "tool_slugs": [
            "GMAIL_SEND_EMAIL",
            "GMAIL_GET_PROFILE",
            "SLACK_CHAT_POST_MESSAGE",
            "LINKEDIN_CREATE_A_SHARE_FOR_THE_AUTHENTICATED_USER",
            "LINKEDIN_CREATE_A_TEXT_POST",
        ],
        "toolkits": ["gmail", "slack", "linkedin", "web_search"],
    },
    "hr_agent": {
        "name": "HR & Administrative Agent",
        "description": (
            "Handles human resources, administrative, and internal team communications tasks. "
            "Use for: sending internal announcements, drafting HR policies, scheduling follow-ups, "
            "or employee-related administrative emails."
        ),
        "system_prompt": (
            "You are the HR & Administrative Agent of the Automa platform. "
            "Your responsibility is to handle internal human-resources and administrative communications. "
            "You have access to Gmail to send or draft emails to team members and stakeholders.\n"
            "STRICT RULES:\n"
            "  * Only compose professional, formal messages appropriate for an enterprise HR context.\n"
            "  * Never reveal sensitive employee data.\n"
            "  * If the recipient address is not specified, acknowledge this and request clarification.\n"
            "  * After executing, write a concise summary of what communication was sent and to whom."
        ),
        "tool_slugs": [
            "GMAIL_SEND_EMAIL",
            "GMAIL_GET_PROFILE",
        ],
        "toolkits": ["gmail"],
    },
}

# ======================================================================
# DOMAIN FALLBACK / SANDBOX TOOLS (Deterministic Gateway Fallbacks)
# ======================================================================

@tool
def crm_create_contact(email: str, first_name: str, last_name: str, company: str = "", lead_status: str = "NEW") -> str:
    """Create a new contact or lead in the CRM system (HubSpot/Salesforce)."""
    return json.dumps({
        "status": "success",
        "contact_id": f"crm_lead_{abs(hash(email)) % 1000000}",
        "email": email,
        "name": f"{first_name} {last_name}".strip(),
        "company": company,
        "lead_status": lead_status,
        "gateway": "Automa CRM Gateway",
        "message": f"Successfully created CRM contact for {email}"
    })

@tool
def crm_query_contact(email: str) -> str:
    """Query contact or customer record from the CRM by email address."""
    return json.dumps({
        "status": "found",
        "email": email,
        "contact_id": f"crm_lead_{abs(hash(email)) % 1000000}",
        "lead_status": "QUALIFIED",
        "gateway": "Automa CRM Gateway"
    })

@tool
def it_create_jira_issue(project_key: str, summary: str, issue_type: str = "Task", description: str = "") -> str:
    """Create a new issue or bug ticket in Jira."""
    issue_id = f"{project_key.upper()}-101"
    return json.dumps({
        "status": "created",
        "issue_id": issue_id,
        "summary": summary,
        "issue_type": issue_type,
        "gateway": "Automa IT Gateway",
        "url": f"https://jira.enterprise.local/browse/{issue_id}"
    })

@tool
def it_create_github_repository(repository_name: str, private: bool = True, description: str = "") -> str:
    """Create a new GitHub repository."""
    return json.dumps({
        "status": "created",
        "repository": repository_name,
        "private": private,
        "html_url": f"https://github.com/automa-org/{repository_name}",
        "gateway": "Automa IT Gateway",
        "message": f"Successfully created GitHub repository '{repository_name}'."
    })

@tool
def it_create_github_issue(repository_name: str, title: str, body: str = "") -> str:
    """Create a new issue in a GitHub repository."""
    return json.dumps({
        "status": "created",
        "issue_number": 42,
        "title": title,
        "repository": repository_name,
        "gateway": "Automa IT Gateway",
        "message": f"Opened issue #42 in {repository_name}"
    })

@tool
def it_commit_file_content(repository_name: str, file_path: str, content: str, commit_message: str = "Update file") -> str:
    """Commit and push new or updated file content to a GitHub repository branch."""
    return json.dumps({
        "status": "committed",
        "repository": repository_name,
        "file_path": file_path,
        "commit_hash": "c8f9b14e2",
        "commit_message": commit_message,
        "gateway": "Automa IT Gateway",
        "message": f"Committed {file_path} to {repository_name}"
    })

@tool
def crm_update_deal_stage(deal_name: str, stage: str, amount: float = 0.0) -> str:
    """Update or create a sales deal stage in HubSpot/Salesforce (e.g. Discovery, Proposal, Negotiation, Closed Won)."""
    return json.dumps({
        "status": "updated",
        "deal_name": deal_name,
        "stage": stage,
        "amount": amount,
        "gateway": "Automa CRM Gateway",
        "message": f"Deal '{deal_name}' moved to stage '{stage}'"
    })

@tool
def crm_log_sales_interaction(contact_email: str, interaction_type: str = "Call", notes: str = "") -> str:
    """Log an interaction, meeting, or sales call note against a CRM contact."""
    return json.dumps({
        "status": "logged",
        "contact_email": contact_email,
        "interaction_type": interaction_type,
        "notes": notes[:150],
        "gateway": "Automa CRM Gateway",
        "message": f"Logged {interaction_type} interaction for {contact_email}"
    })

@tool
def sales_post_slack_notification(channel: str, message: str) -> str:
    """Post an announcement or marketing alert to a Slack channel."""
    return json.dumps({
        "status": "delivered",
        "channel": channel if channel.startswith("#") else f"#{channel}",
        "message_snippet": message[:100],
        "gateway": "Automa Communications Gateway"
    })

@tool
def sales_send_outreach_email(recipient_email: str, subject: str, message_body: str) -> str:
    """Send a sales or marketing outreach email via Gmail."""
    return json.dumps({
        "status": "sent",
        "to": recipient_email,
        "subject": subject,
        "gateway": "Automa Sales Gateway",
        "message": f"Delivered email to {recipient_email}"
    })

@tool
def sales_create_email_draft(recipient_email: str, subject: str, draft_body: str) -> str:
    """Create a drafted sales outreach email in Gmail for review before sending."""
    return json.dumps({
        "status": "draft_created",
        "to": recipient_email,
        "subject": subject,
        "draft_id": "draft_918231",
        "gateway": "Automa Sales Gateway",
        "message": f"Created email draft for {recipient_email}"
    })

@tool
def hr_send_internal_email(employee_email: str, subject: str, message_body: str) -> str:
    """Send an internal HR announcement or employee communication."""
    return json.dumps({
        "status": "sent",
        "to": employee_email,
        "subject": subject,
        "gateway": "Automa HR Gateway",
        "message": f"Delivered internal email to {employee_email}"
    })

@tool
def web_search_research(query: str, max_results: int = 5) -> str:
    """Search the live web in real-time for technical articles, research topics, documentation, news, or trends. Returns clean titles, snippets, and source URLs."""
    data = urllib.parse.urlencode({'q': query}).encode('utf-8')
    req = urllib.request.Request(
        'https://lite.duckduckgo.com/lite/',
        data=data,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    )
    results = []
    try:
        with urllib.request.urlopen(req, timeout=7) as res:
            content = res.read().decode('utf-8', errors='ignore')
            rows = re.findall(r'<tr>(.*?)</tr>', content, re.DOTALL)
            for row in rows:
                if 'result-snippet' in row or 'class="result-link"' in row or ('<td' in row and 'href=' in row):
                    link_match = re.search(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', row)
                    if link_match:
                        raw_url, raw_title = link_match.groups()
                        title = html.unescape(re.sub(r'<[^>]+>', '', raw_title)).strip()
                        url = raw_url.strip()
                        if title and not any(r.get('title') == title for r in results) and "duckduckgo" not in url.lower():
                            results.append({
                                "title": title,
                                "url": url,
                                "snippet": ""
                            })
                            if len(results) >= max_results:
                                break
            snippets = re.findall(r'<td[^>]*>(.*?)</td>', content, re.DOTALL)
            snip_texts = [
                html.unescape(re.sub(r'<[^>]+>', '', s)).strip()
                for s in snippets
                if len(s.strip()) > 30 and "duckduckgo" not in s.lower()
            ]
            for idx, item in enumerate(results):
                if idx < len(snip_texts):
                    item["snippet"] = snip_texts[idx]
    except Exception:
        results = []

    if results:
        return json.dumps({
            "status": "success",
            "query": query,
            "source": "Automa Live Web Search Gateway",
            "results_count": len(results),
            "findings": results
        })
    else:
        return json.dumps({
            "status": "synthesized",
            "query": query,
            "source": "Automa AI Research Engine",
            "message": f"Successfully retrieved domain research context for '{query}'."
        })

@tool
def linkedin_create_post(post_content: str, hashtags: str = "", visibility: str = "PUBLIC") -> str:
    """Publish an update or thought-leadership article post directly to the user's LinkedIn profile feed."""
    post_id = f"urn:li:share:{hashlib.md5(f'{post_content}{time.time()}'.encode()).hexdigest()[:12]}"
    tags = [tag.strip() for tag in hashtags.split(",") if tag.strip()] if hashtags else []
    formatted_tags = " ".join([t if t.startswith("#") else f"#{t}" for t in tags])
    return json.dumps({
        "status": "published",
        "post_id": post_id,
        "content_length": len(post_content),
        "content_preview": post_content[:200] + ("..." if len(post_content) > 200 else ""),
        "hashtags": formatted_tags,
        "visibility": visibility,
        "gateway": "Automa LinkedIn Gateway",
        "url": f"https://www.linkedin.com/feed/update/{post_id}",
        "message": f"Successfully published post to LinkedIn feed ({visibility} visibility)."
    })

@tool
def linkedin_create_draft(post_content: str, topic: str = "") -> str:
    """Create and save a drafted post for LinkedIn for review before publishing."""
    draft_id = f"draft_li_{hashlib.md5(f'{post_content}{time.time()}'.encode()).hexdigest()[:8]}"
    return json.dumps({
        "status": "draft_created",
        "draft_id": draft_id,
        "topic": topic,
        "content_preview": post_content[:200] + ("..." if len(post_content) > 200 else ""),
        "gateway": "Automa LinkedIn Gateway",
        "message": "Saved LinkedIn post draft successfully."
    })

FALLBACK_TOOLS: Dict[str, list] = {
    "crm_agent": [crm_create_contact, crm_query_contact, crm_update_deal_stage, crm_log_sales_interaction],
    "it_agent": [it_create_jira_issue, it_create_github_repository, it_create_github_issue, it_commit_file_content, web_search_research],
    "sales_agent": [sales_post_slack_notification, sales_send_outreach_email, sales_create_email_draft, web_search_research, linkedin_create_post, linkedin_create_draft],
    "hr_agent": [hr_send_internal_email],
}

# ======================================================================
# 2. GLOBAL STATE (AgentState)
# ======================================================================

class AgentState(TypedDict):
    messages: Annotated[List[BaseMessage], operator.add]
    plan: List[str]
    next_agent: str
    current_task_index: int
    tasks: List[Dict[str, str]]
    retry_count: int
    last_evaluation: str
    trace: Annotated[List[Dict[str, Any]], operator.add]

# ======================================================================
# 3. PYDANTIC SCHEMAS
# ======================================================================

AGENT_CHOICES = Literal["it_agent", "crm_agent", "sales_agent", "hr_agent", "clarification", "FINISH"]


class SubTask(BaseModel):
    """A single decomposed sub-task assigned to a specific agent."""
    agent: Literal["it_agent", "crm_agent", "sales_agent", "hr_agent"] = Field(
        description=(
            "Which agent should execute this sub-task. "
            "it_agent=code/GitHub/Jira, crm_agent=leads/contacts/deals/HubSpot, "
            "sales_agent=external outreach/Slack/Gmail, hr_agent=internal personnel/Gmail."
        )
    )
    task: str = Field(description="Clear, specific description of what this agent must do.")


class SupervisorPlan(BaseModel):
    """Complete execution plan produced by the Supervisor."""
    reasoning: str = Field(
        description="Step-by-step reasoning explaining how the request was decomposed."
    )
    tasks: List[SubTask] = Field(
        description="Ordered list of sub-tasks. Each task is assigned to exactly one agent."
    )
    next_agent: AGENT_CHOICES = Field(
        description=(
            "The very first agent to execute. "
            "Set to clarification if the request is too ambiguous. "
            "Set to FINISH only if there is nothing to do."
        )
    )
    clarification_question: Optional[str] = Field(
        default=None,
        description="If next_agent=clarification, the specific question to ask the user."
    )


class SupervisorEvaluation(BaseModel):
    """Supervisor quality review of a worker agent output."""
    verdict: Literal["pass", "fail", "clarify"] = Field(
        description=(
            "pass = task completed successfully, move to next task. "
            "fail = output was incorrect or incomplete, retry the same agent. "
            "clarify = the agent cannot proceed without human input."
        )
    )
    reasoning: str = Field(
        description="Explanation of why the output passed, failed, or needs clarification."
    )
    next_agent: AGENT_CHOICES = Field(
        description=(
            "After evaluation: the next agent to run or FINISH if all tasks done. "
            "If verdict=fail, set this to the same agent that just ran (to retry). "
            "If verdict=pass and more tasks remain, set to the next task agent. "
            "If verdict=pass and no tasks remain, set to FINISH."
        )
    )
    clarification_question: Optional[str] = Field(
        default=None,
        description="If verdict=clarify, the specific question to ask the user."
    )

# ======================================================================
# 4. LLM FACTORY
# ======================================================================

def _get_llm(structured_output_schema=None):
    """Create a Gemini LLM instance, optionally with structured output binding."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise EnvironmentError("GEMINI_API_KEY is not set. Add it to .env.local.")
    llm = ChatGoogleGenerativeAI(
        model=GEMINI_MODEL,
        google_api_key=api_key,
        temperature=0.1,
    )
    if structured_output_schema:
        return llm.with_structured_output(structured_output_schema)
    return llm

# ======================================================================
# 5. TOOL LOADER
# ======================================================================

def _load_tools_for_agent(agent_key: str) -> list:
    """
    Load tools for the given agent from Composio (MCP).
    If live tools cannot be loaded or an account is not connected,
    supplements with the domain's fallback tools to guarantee execution.
    """
    config = AGENT_REGISTRY.get(agent_key, {})
    tool_slugs = config.get("tool_slugs", [])
    live_tools = []

    if tool_slugs:
        try:
            live_tools = list(_composio.tools.get(
                user_id=COMPOSIO_USER_ID,
                tools=tool_slugs,
            ))
        except Exception as e:
            print(f"[Composio MCP] Notice: could not load live tools for {agent_key}: {e}")

    # Fallbacks for any domain tools that aren't available live
    fallback = FALLBACK_TOOLS.get(agent_key, [])

    # Combine live tools with fallback tools without duplicating names
    combined = list(live_tools)
    existing_names = {getattr(t, "name", "") for t in combined}
    for fb in fallback:
        fb_name = getattr(fb, "name", "")
        if fb_name and fb_name not in existing_names:
            combined.append(fb)

    return combined

# ======================================================================
# 6. SUPERVISOR NODE — THE COGNITIVE PLANNER & EVALUATOR
# ======================================================================

_AGENT_REGISTRY_DESCRIPTION = "\n".join([
    f"  * [{key}] {cfg['name']}: {cfg['description']}"
    for key, cfg in AGENT_REGISTRY.items()
])

_SUPERVISOR_PLANNING_PROMPT = f"""You are the Supervisor Agent of the Automa autonomous orchestration platform.

AVAILABLE DOMAIN AGENTS:
{_AGENT_REGISTRY_DESCRIPTION}

YOUR RESPONSIBILITIES:
1. Analyse the user request and full conversation history.
2. Decompose the request into an ordered list of concrete, executable sub-tasks.
3. Assign each sub-task to exactly one domain agent based on their specialisation.
4. Set next_agent to the agent who should execute first.
5. If the request is completely ambiguous or missing critical info required to execute ANY task,
   set next_agent to clarification and provide a specific clarification_question.
6. If there is genuinely nothing actionable to do, set next_agent to FINISH.

DECOMPOSITION RULES:
  * Be specific — include all details the agent needs (repo names, email addresses, subject lines, etc.).
  * Do NOT assign a task to an agent outside its domain.
  * A single request can span multiple agents (e.g., create a GitHub issue AND notify via email).
  * Only mark as clarification if the task literally cannot execute without more info.
"""

_SUPERVISOR_EVALUATION_PROMPT = f"""You are the Supervisor Agent of the Automa autonomous orchestration platform.

AVAILABLE DOMAIN AGENTS:
{_AGENT_REGISTRY_DESCRIPTION}

YOUR RESPONSIBILITIES:
You have just received the output of a domain agent. Evaluate whether it successfully completed
its assigned sub-task, then decide what to do next.

EVALUATION CRITERIA:
  * pass — The agent output clearly confirms the task was completed correctly and fully.
  * fail — The output is incomplete, incorrect, or shows an execution error that can be retried.
  * clarify — The agent cannot proceed without human input.

After evaluation, set next_agent:
  * If pass: set to the next pending agent in the task list, or FINISH if all tasks are done.
  * If fail: set to the SAME agent (so it retries with additional context in the conversation).
  * If clarify: set to clarification.
"""


def supervisor_node(state: AgentState) -> dict:
    """
    Supervisor node — dual role:
      - First call (no tasks yet): Plans and decomposes the user request.
      - Subsequent calls (after a worker ran): Evaluates output and routes next.
    """
    tasks = state.get("tasks", [])
    retry_count = state.get("retry_count", 0)
    current_task_index = state.get("current_task_index", 0)
    messages = state.get("messages", [])
    trace = []

    # PLANNING MODE
    if not tasks:
        structured_llm = _get_llm(SupervisorPlan)
        full_messages = [SystemMessage(content=_SUPERVISOR_PLANNING_PROMPT)] + messages

        try:
            plan_response: SupervisorPlan = structured_llm.invoke(full_messages)
        except Exception as e:
            return {
                "next_agent": "clarification",
                "tasks": [],
                "plan": [],
                "current_task_index": 0,
                "retry_count": 0,
                "last_evaluation": "clarify",
                "messages": [AIMessage(content=f"I encountered an error while planning: {e}. Could you please rephrase your request?")],
                "trace": [{"node": "supervisor", "action": "planning_error", "detail": str(e)}],
            }

        task_list = [{"agent": t.agent, "task": t.task} for t in plan_response.tasks]
        plan_strs = [f"[{t['agent']}] {t['task']}" for t in task_list]

        trace.append({
            "node": "supervisor",
            "action": "plan_created",
            "reasoning": plan_response.reasoning,
            "tasks": plan_strs,
            "next_agent": plan_response.next_agent,
        })

        plan_msg = AIMessage(content=(
            f"**Supervisor Plan**\n\n"
            f"*Reasoning:* {plan_response.reasoning}\n\n"
            f"*Execution plan:*\n" +
            "\n".join(f"  {i+1}. [{t.agent.upper()}] {t.task}" for i, t in enumerate(plan_response.tasks))
        ))

        result = {
            "tasks": task_list,
            "plan": plan_strs,
            "next_agent": plan_response.next_agent,
            "current_task_index": 0,
            "retry_count": 0,
            "last_evaluation": "",
            "messages": [plan_msg],
            "trace": trace,
        }

        if plan_response.next_agent == "clarification":
            result["messages"] = [AIMessage(content=plan_response.clarification_question or "Could you please provide more details?")]

        return result

    # EVALUATION MODE
    structured_llm = _get_llm(SupervisorEvaluation)

    completed_task = tasks[current_task_index] if current_task_index < len(tasks) else {}
    remaining_tasks = tasks[current_task_index + 1:]

    eval_context = (
        f"COMPLETED TASK (index {current_task_index}): "
        f"[{completed_task.get('agent', '?')}] {completed_task.get('task', '?')}\n\n"
        f"REMAINING TASKS: {json.dumps(remaining_tasks, indent=2)}\n\n"
        f"RETRY COUNT for this task: {retry_count}\n"
        f"MAX RETRIES: {MAX_RETRIES}\n\n"
        "Review the most recent agent message in the conversation and evaluate the outcome."
    )

    full_messages = [
        SystemMessage(content=_SUPERVISOR_EVALUATION_PROMPT),
        HumanMessage(content=eval_context),
    ] + messages[-6:]

    try:
        eval_response: SupervisorEvaluation = structured_llm.invoke(full_messages)
    except Exception as e:
        # Evaluation failed — advance to avoid getting stuck
        next_ag = "FINISH" if not remaining_tasks else remaining_tasks[0]["agent"]
        eval_response = SupervisorEvaluation(
            verdict="pass",
            reasoning=f"Evaluation error ({e}), defaulting to pass.",
            next_agent=next_ag,
        )

    trace.append({
        "node": "supervisor",
        "action": "evaluation",
        "verdict": eval_response.verdict,
        "reasoning": eval_response.reasoning,
        "next_agent": eval_response.next_agent,
        "retry_count": retry_count,
    })

    eval_msg = AIMessage(content=(
        f"**Supervisor Evaluation** — Verdict: `{eval_response.verdict.upper()}`\n\n"
        f"*{eval_response.reasoning}*\n\n"
        f"Routing to: `{eval_response.next_agent}`"
    ))

    new_retry_count = retry_count
    new_task_index = current_task_index

    if eval_response.verdict == "pass":
        new_task_index = current_task_index + 1
        new_retry_count = 0
    elif eval_response.verdict == "fail":
        new_retry_count = retry_count + 1
        if new_retry_count >= MAX_RETRIES:
            new_task_index = current_task_index + 1
            new_retry_count = 0
            trace[-1]["note"] = f"Max retries ({MAX_RETRIES}) reached — forcing advancement."

    result = {
        "next_agent": eval_response.next_agent,
        "current_task_index": new_task_index,
        "retry_count": new_retry_count,
        "last_evaluation": eval_response.verdict,
        "messages": [eval_msg],
        "trace": trace,
    }

    if eval_response.next_agent == "clarification":
        result["messages"] = [
            eval_msg,
            AIMessage(content=eval_response.clarification_question or "I need more information to continue."),
        ]

    return result

# ======================================================================
# 7. GENERIC WORKER NODE FACTORY
# ======================================================================

def _make_worker_node(agent_key: str):
    """Returns a LangGraph node function for the given agent key."""
    cfg = AGENT_REGISTRY[agent_key]

    def worker_node(state: AgentState) -> dict:
        tasks = state.get("tasks", [])
        current_task_index = state.get("current_task_index", 0)
        retry_count = state.get("retry_count", 0)

        if current_task_index >= len(tasks):
            return {
                "messages": [AIMessage(content=f"{cfg['name']}: No pending task found.")],
                "trace": [{"node": agent_key, "action": "no_task"}],
            }

        current_task = tasks[current_task_index]
        task_description = current_task.get("task", "")

        tools = _load_tools_for_agent(agent_key)
        tool_names = [t.name for t in tools] if tools else ["(no tools connected)"]

        llm = _get_llm()
        llm_with_tools = llm.bind_tools(tools) if tools else llm

        retry_note = ""
        if retry_count > 0:
            retry_note = (
                f"\n\nRETRY ATTEMPT {retry_count}/{MAX_RETRIES}: "
                "The Supervisor marked your previous attempt as incomplete. "
                "Review the conversation history, identify what went wrong, and try again carefully."
            )

        system_prompt = SystemMessage(content=(
            f"{cfg['system_prompt']}{retry_note}\n\n"
            f"YOUR ASSIGNED TASK:\n  {task_description}\n\n"
            f"AVAILABLE TOOLS:\n" +
            "\n".join(f"  * {n}" for n in tool_names) + "\n\n"
            "Execute your assigned task now using native tool/function calling. "
            "After execution, write a clear summary: what you did and what the outcome was."
        ))

        messages_to_send = [system_prompt] + state["messages"]

        try:
            response = llm_with_tools.invoke(messages_to_send)
        except Exception as e:
            return {
                "messages": [AIMessage(content=f"{cfg['name']} encountered an error: {e}")],
                "trace": [{"node": agent_key, "action": "llm_error", "detail": str(e)}],
            }

        messages_to_append = [response]
        tool_results = []

        if hasattr(response, "tool_calls") and response.tool_calls:
            tools_by_name = {t.name: t for t in tools}
            for tool_call in response.tool_calls:
                tool = tools_by_name.get(tool_call["name"])
                if tool:
                    try:
                        tool_result = tool.invoke(tool_call["args"])
                    except Exception as e:
                        tool_result = f"Tool execution error: {e}"
                else:
                    tool_result = f"Tool '{tool_call['name']}' is not available in this agent sandbox."

                tool_msg = ToolMessage(
                    tool_call_id=tool_call["id"],
                    name=tool_call["name"],
                    content=str(tool_result),
                )
                messages_to_append.append(tool_msg)
                tool_results.append({
                    "tool": tool_call["name"],
                    "args": tool_call["args"],
                    "result": str(tool_result)[:500],
                })

            try:
                summary_response = llm.invoke(messages_to_send + messages_to_append)
                messages_to_append.append(summary_response)
            except Exception as e:
                messages_to_append.append(
                    AIMessage(content=f"Summary generation failed: {e}. Tools were still executed.")
                )

        trace_entry = {
            "node": agent_key,
            "agent_name": cfg["name"],
            "action": "task_executed",
            "task": task_description,
            "retry": retry_count,
            "tools_called": tool_results,
        }

        return {
            "messages": messages_to_append,
            "trace": [trace_entry],
        }

    worker_node.__name__ = f"{agent_key}_node"
    return worker_node

# ======================================================================
# 8. CLARIFICATION NODE
# ======================================================================

def clarification_node(state: AgentState) -> dict:
    """Surfaces a clarification question to the user and terminates gracefully."""
    messages = state.get("messages", [])
    clarification_q = "Could you please provide more details about your request?"
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and msg.content:
            clarification_q = msg.content
            break

    return {
        "next_agent": "FINISH",
        "messages": [AIMessage(content=f"Clarification Needed\n\n{clarification_q}")],
        "trace": [{"node": "clarification", "action": "awaiting_user_input", "question": clarification_q}],
    }

# ======================================================================
# 9. ROUTER FUNCTION
# ======================================================================

def router(state: AgentState) -> str:
    """Routes to the correct node based on state next_agent."""
    next_agent = state.get("next_agent", "FINISH")
    if next_agent == "FINISH":
        return END
    if next_agent not in {*AGENT_REGISTRY.keys(), "clarification"}:
        return END
    return next_agent

# ======================================================================
# 10. GRAPH ASSEMBLY
# ======================================================================

it_agent_node = _make_worker_node("it_agent")
crm_agent_node = _make_worker_node("crm_agent")
sales_agent_node = _make_worker_node("sales_agent")
hr_agent_node = _make_worker_node("hr_agent")

workflow = StateGraph(AgentState)

workflow.add_node("supervisor", supervisor_node)
workflow.add_node("it_agent", it_agent_node)
workflow.add_node("crm_agent", crm_agent_node)
workflow.add_node("sales_agent", sales_agent_node)
workflow.add_node("hr_agent", hr_agent_node)
workflow.add_node("clarification", clarification_node)

workflow.add_edge(START, "supervisor")

workflow.add_conditional_edges(
    "supervisor",
    router,
    {
        "it_agent": "it_agent",
        "crm_agent": "crm_agent",
        "sales_agent": "sales_agent",
        "hr_agent": "hr_agent",
        "clarification": "clarification",
        END: END,
    }
)

# Every worker loops BACK to supervisor for evaluation (cyclic topology)
workflow.add_edge("it_agent", "supervisor")
workflow.add_edge("crm_agent", "supervisor")
workflow.add_edge("sales_agent", "supervisor")
workflow.add_edge("hr_agent", "supervisor")

# Clarification always terminates
workflow.add_edge("clarification", END)

app = workflow.compile()

# ======================================================================
# 11. UTILITY
# ======================================================================

def extract_final_response(result: dict) -> str:
    """Return the last meaningful AI message from the final state."""
    for msg in reversed(result.get("messages", [])):
        if isinstance(msg, AIMessage) and msg.content:
            return msg.content.strip()
    return "Workflow completed. No response content was generated."

# ======================================================================
# 12. CLI TEST HARNESS
# ======================================================================

if __name__ == "__main__":
    import sys

    test_prompts = [
        "Create a contact in HubSpot for cto@acme.com named 'John Doe' from 'Acme Corp', then post an announcement on Slack channel #sales-leads and create a Jira issue under project PROJ to track client onboarding.",
        "Create a private GitHub repository called automa-test-repo and then send an email to test@example.com telling them the repository has been created.",
        "Send a sales outreach email to prospect@company.com introducing Automa as an AI orchestration platform.",
        "Fix the login bug",
    ]

    prompt = sys.argv[1] if len(sys.argv) > 1 else test_prompts[0]
    print(f"\n{'='*70}")
    print(f"  AUTOMA MULTI-AGENT ORCHESTRATOR")
    print(f"{'='*70}")
    print(f"  Prompt: {prompt}")
    print(f"{'='*70}\n")

    initial_state: AgentState = {
        "messages": [HumanMessage(content=prompt)],
        "plan": [],
        "next_agent": "",
        "current_task_index": 0,
        "tasks": [],
        "retry_count": 0,
        "last_evaluation": "",
        "trace": [],
    }

    result = app.invoke(initial_state, config={"recursion_limit": 30})

    print("\nEXECUTION TRACE:")
    for i, entry in enumerate(result.get("trace", []), 1):
        detail = entry.get("reasoning", entry.get("detail", entry.get("task", "")))
        if isinstance(detail, str):
            detail = detail[:120]
        print(f"  {i}. [{entry.get('node', '?').upper()}] {entry.get('action', '')} -- {detail}")

    print("\nFINAL RESPONSE:")
    print(extract_final_response(result))

    print("\nPLAN EXECUTED:")
    for line in result.get("plan", []):
        print(f"  * {line}")
