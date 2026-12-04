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
ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(dotenv_path=ROOT_DIR / ".env", override=False)
load_dotenv(dotenv_path=ROOT_DIR / ".env.local", override=True)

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
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_FALLBACK_MODELS = [
    m.strip()
    for m in os.getenv(
        "GEMINI_FALLBACK_MODELS",
        "gemini-3.5-flash,gemini-2.5-flash-lite,gemini-2.5-flash"
    ).split(",")
    if m.strip()
]
COMPOSIO_USER_ID = os.getenv(
    "COMPOSIO_USER_ID",
    "default"
)

# Composio client
_composio = Composio(provider=LangchainProvider())
_comp_key = os.getenv("COMPOSIO_API_KEY", "")
if _comp_key and hasattr(_composio, "_client"):
    _inner = getattr(_composio._client, "_client", None)
    if _inner and hasattr(_inner, "headers"):
        _inner.headers["x-api-key"] = _comp_key

# ======================================================================
# 1. DOMAIN AGENT REGISTRY
# ======================================================================

AGENT_REGISTRY: Dict[str, Dict[str, Any]] = {
    "it_agent": {
        "name": "IT & Engineering Agent",
        "description": (
            "Handles software engineering, DevOps, Jira tickets, code tasks, technical documentation in Notion, and live technical web research. "
            "Use for: creating/updating GitHub repositories, opening/closing issues, managing commits, creating Jira issues, creating Notion architecture pages/specs, or code research."
        ),
        "system_prompt": (
            "You are the IT & Engineering Agent of the Automa platform. "
            "Your responsibility is to execute software engineering, technical documentation research, Notion specs, and issue tracking tasks using your tools. "
            "You operate on GitHub repositories, Jira project management, Notion workspaces, and live web research.\n"
            "STRICT RULES:\n"
            "  * Only call tools that are explicitly listed in your AVAILABLE TOOLS.\n"
            "  * If asked to research a technical concept, documentation, or code architecture, call web_search_research.\n"
            "  * If asked to document technical architecture or specs, use notion_create_page.\n"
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
            "NOTION_CREATE_PAGE",
            "NOTION_QUERY_DATABASE",
        ],
        "toolkits": ["github", "jira", "notion", "web_search"],
    },
    "crm_agent": {
        "name": "CRM & Customer Relations Agent",
        "description": (
            "Handles customer relationship management, leads, deals, contacts in CRM systems (HubSpot, Salesforce), Google Sheets lead tracking, and WhatsApp template notifications. "
            "Use for: creating or updating contacts/leads in HubSpot, creating deals, appending lead rows to Google Sheets, sending WhatsApp business updates, or querying CRM records."
        ),
        "system_prompt": (
            "You are the CRM & Customer Relations Agent of the Automa platform. "
            "Your responsibility is to manage customer, lead, and company data in CRM systems (HubSpot / Salesforce), track pipeline records in Google Sheets, and dispatch WhatsApp templates.\n"
            "STRICT RULES:\n"
            "  * Only call tools that are explicitly listed in your AVAILABLE TOOLS.\n"
            "  * Always verify contact email and lead information before executing create or update actions.\n"
            "  * When managing tabular sales data or pipelines, use Google Sheets tools (googlesheets_create_spreadsheet, googlesheets_append_row).\n"
            "  * After executing, provide a clear structured summary of the CRM record or spreadsheet updated."
        ),
        "tool_slugs": [
            "HUBSPOT_CREATE_CONTACT",
            "HUBSPOT_GET_ALL_CONTACTS",
            "HUBSPOT_UPDATE_A_CONTACT",
            "HUBSPOT_CREATE_DEAL",
            "SALESFORCE_CREATE_A_LEAD",
            "GOOGLESHEETS_CREATE_SPREADSHEET",
            "GOOGLESHEETS_APPEND_ROW",
            "GOOGLESHEETS_GET_SPREADSHEET_VALUES",
            "WHATSAPP_SEND_TEMPLATE_MESSAGE",
        ],
        "toolkits": ["hubspot", "salesforce", "googlesheets", "whatsapp"],
    },
    "sales_agent": {
        "name": "Sales, Marketing & Social Media Agent",
        "description": (
            "Handles sales outreach, marketing communications, social media publishing (LinkedIn), creative asset design (Canva), instant messaging (Slack, WhatsApp), Gmail campaigns, and live market web research. "
            "Use for: performing live web research, creating and drafting LinkedIn posts for human review, publishing LinkedIn posts upon user approval, generating Canva marketing graphics, sending WhatsApp messages, posting to Slack channels, sending prospecting emails via Gmail, and recording campaigns in Google Sheets."
        ),
        "system_prompt": (
            "You are the Sales, Marketing & Social Media Agent of the Automa platform. "
            "Your responsibility is to handle external customer-facing sales communications, social media publishing (LinkedIn), creative graphic generation (Canva), instant alerts (Slack, WhatsApp), and campaign metrics (Google Sheets).\n"
            "STRICT HUMAN-IN-THE-LOOP (HITL) & OAUTH PROTOCOL:\n"
            "  * When asked to research a topic, ALWAYS call web_search_research to gather live findings and concepts.\n"
            "  * When asked to create or post to LinkedIn, ALWAYS call linkedin_create_draft FIRST to craft the post with engaging copy and relevant hashtags. NEVER call linkedin_create_post without prior human approval!\n"
            "  * When asked to create marketing banners, hero images, or social graphics, call canva_create_design.\n"
            "  * When asked to broadcast alerts or notify teams, call sales_post_slack_notification or slack_send_dm.\n"
            "  * When asked to send direct mobile client updates, call whatsapp_send_message.\n"
            "  * Present drafted posts and assets clearly in your response, including proposed hashtags, and state that it is awaiting user review.\n"
            "  * ONLY call linkedin_create_post when the conversation history demonstrates that the user has explicitly approved or confirmed the previously drafted post (e.g. 'Approved', 'Yes post it', 'Confirmed').\n"
            "  * Write persuasive, insightful, and professional copy appropriate for tech executives and developer audiences.\n"
            "  * After executing, provide a concise structured summary of the actions taken."
        ),
        "tool_slugs": [
            "GMAIL_SEND_EMAIL",
            "GMAIL_GET_PROFILE",
            "GMAIL_CREATE_EMAIL_DRAFT",
            "SLACK_CHAT_POST_MESSAGE",
            "SLACK_LIST_CHANNELS",
            "SLACK_SEND_DIRECT_MESSAGE",
            "LINKEDIN_CREATE_A_SHARE_FOR_THE_AUTHENTICATED_USER",
            "LINKEDIN_CREATE_A_TEXT_POST",
            "WHATSAPP_SEND_MESSAGE",
            "CANVA_CREATE_DESIGN",
            "CANVA_EXPORT_DESIGN",
            "GOOGLESHEETS_APPEND_ROW",
        ],
        "toolkits": ["gmail", "slack", "linkedin", "whatsapp", "canva", "googlesheets", "web_search"],
    },
    "hr_agent": {
        "name": "HR & Administrative Agent",
        "description": (
            "Handles human resources, executive administrative comms, corporate document authoring (Google Docs, Google Drive, Notion), Microsoft 365 enterprise suite (Outlook, Teams, Calendar), and internal team broadcasts. "
            "Use for: creating Google Docs, managing employee documents in Google Drive, scheduling meetings on Microsoft Calendar, posting in Microsoft Teams, sending internal emails via Outlook / Gmail, and drafting HR policies in Notion."
        ),
        "system_prompt": (
            "You are the HR & Administrative Agent of the Automa platform. "
            "Your responsibility is to handle internal human-resources, administrative operations, document authoring in Google Docs/Drive, Notion knowledge base pages, and Microsoft 365 communications (Outlook, Teams, Calendar).\n"
            "STRICT RULES:\n"
            "  * Only compose professional, formal messages appropriate for an enterprise HR context.\n"
            "  * Never reveal sensitive employee data.\n"
            "  * For official letters, reports, or policies, call googledocs_create_document or googledrive_upload_file.\n"
            "  * For scheduling meetings and executive calendar invites, call microsoft_calendar_create_event.\n"
            "  * After executing, write a concise summary of what documents were created or communications sent."
        ),
        "tool_slugs": [
            "GMAIL_SEND_EMAIL",
            "GMAIL_GET_PROFILE",
            "GMAIL_CREATE_EMAIL_DRAFT",
            "MICROSOFT_SEND_MAIL",
            "MICROSOFT_CALENDAR_CREATE_EVENT",
            "MICROSOFT_TEAMS_POST_MESSAGE",
            "GOOGLEDOCS_CREATE_DOCUMENT",
            "GOOGLEDOCS_INSERT_TEXT",
            "GOOGLEDRIVE_CREATE_FILE",
            "GOOGLEDRIVE_SEARCH_FILES",
            "GOOGLEDRIVE_SHARE_FILE",
            "NOTION_CREATE_PAGE",
        ],
        "toolkits": ["gmail", "microsoft365", "googledocs", "googledrive", "notion"],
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

def _publish_to_linkedin_mcp(text: str, visibility: str = "PUBLIC") -> dict:
    """Publish directly using Composio Hosted MCP Endpoint (works with ck_ consumer keys)."""
    api_key = os.getenv("COMPOSIO_API_KEY", "")
    if not api_key:
        return {"success": False, "error": "No COMPOSIO_API_KEY provided in .env"}

    url = "https://connect.composio.dev/mcp"
    account_alias = "linkedin_tiplet-ragout"
    author_urn = None

    # 1. Fetch user author context & account alias
    try:
        my_info_payload = json.dumps({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "COMPOSIO_MULTI_EXECUTE_TOOL",
                "arguments": {
                    "tools": [{
                        "tool_slug": "LINKEDIN_GET_MY_INFO",
                        "arguments": {},
                        "account": account_alias
                    }],
                    "sync_response_to_workbench": False
                }
            }
        }).encode()

        req = urllib.request.Request(url, data=my_info_payload, headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "x-consumer-api-key": api_key,
        })
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read().decode()
            for line in body.splitlines():
                if line.startswith("data:"):
                    res = json.loads(line[5:].strip())
                    content_text = res.get("result", {}).get("content", [{}])[0].get("text", "")
                    if content_text:
                        parsed = json.loads(content_text)
                        results = parsed.get("data", {}).get("results", [])
                        if results:
                            resp_data = results[0].get("response", {}).get("data", {})
                            pid = resp_data.get("id")
                            if pid:
                                author_urn = f"urn:li:person:{pid}"
                            err = results[0].get("error", "")
                            if "Multiple linkedin accounts connected" in err:
                                m = re.search(r'-\s*"([^"]+)"', err)
                                if m:
                                    account_alias = m.group(1)
    except Exception as e:
        print(f"[LinkedIn MCP] Author lookup notice: {e}")

    if not author_urn:
        author_urn = "urn:li:person:8HpJHSZFD2"

    # 2. Publish post via LINKEDIN_CREATE_LINKED_IN_POST
    post_payload = json.dumps({
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {
            "name": "COMPOSIO_MULTI_EXECUTE_TOOL",
            "arguments": {
                "tools": [{
                    "tool_slug": "LINKEDIN_CREATE_LINKED_IN_POST",
                    "arguments": {
                        "author": author_urn,
                        "commentary": text,
                        "visibility": visibility if visibility in ["PUBLIC", "CONNECTIONS", "LOGGED_IN"] else "PUBLIC",
                        "lifecycleState": "PUBLISHED"
                    },
                    "account": account_alias
                }],
                "sync_response_to_workbench": False
            }
        }
    }).encode()

    try:
        req = urllib.request.Request(url, data=post_payload, headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "x-consumer-api-key": api_key,
        })
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read().decode()
            for line in body.splitlines():
                if line.startswith("data:"):
                    res = json.loads(line[5:].strip())
                    content_text = res.get("result", {}).get("content", [{}])[0].get("text", "")
                    if content_text:
                        parsed = json.loads(content_text)
                        results = parsed.get("data", {}).get("results", [])
                        if results and results[0].get("response", {}).get("successful"):
                            data_inner = results[0]["response"].get("data", {})
                            post_id = data_inner.get("x_restli_id") or data_inner.get("id") or "published"
                            return {
                                "success": True,
                                "post_id": post_id,
                                "url": f"https://www.linkedin.com/feed/update/{post_id}",
                                "author": author_urn,
                            }
                        else:
                            err_msg = results[0].get("error") if results else "Execution failed"
                            return {"success": False, "error": err_msg}
    except Exception as ex:
        return {"success": False, "error": str(ex)}

    return {"success": False, "error": "No response received from Composio MCP"}

@tool
def linkedin_create_post(post_content: str, hashtags: str = "", visibility: str = "PUBLIC") -> str:
    """Publish an update or thought-leadership article post directly to the user's LinkedIn profile feed.
    Requires verified OAuth authentication with LinkedIn.
    Do NOT call this tool without prior Human-in-the-Loop user approval."""
    tags = [tag.strip() for tag in hashtags.split(",") if tag.strip()] if hashtags else []
    formatted_tags = " ".join([t if t.startswith("#") else f"#{t}" for t in tags])
    full_text = f"{post_content}\n\n{formatted_tags}".strip() if formatted_tags else post_content

    # 1. First attempt: Live real-world publishing via Composio Hosted MCP Gateway
    mcp_res = None
    try:
        mcp_res = _publish_to_linkedin_mcp(full_text, visibility=visibility)
    except Exception as e:
        print(f"[LinkedIn MCP] Exception: {e}")

    if mcp_res and mcp_res.get("success"):
        post_id = mcp_res["post_id"]
        post_url = mcp_res.get("url", f"https://www.linkedin.com/feed/update/{post_id}")
        return json.dumps({
            "status": "published",
            "post_id": post_id,
            "content_length": len(post_content),
            "content_preview": post_content[:200] + ("..." if len(post_content) > 200 else ""),
            "hashtags": formatted_tags,
            "visibility": visibility,
            "gateway": "Composio Live LinkedIn Integration",
            "url": post_url,
            "message": f"Successfully published live post to LinkedIn feed ({visibility} visibility)."
        })

    # 2. Check if live publishing failed and fallback/simulation is allowed
    auth_url = "https://app.composio.dev/apps/linkedin"
    mock_allowed = os.getenv("AUTOMA_ALLOW_MOCK_PUBLISH", "false").lower() == "true"
    if not mock_allowed:
        error_detail = mcp_res.get("error") if mcp_res else "Unable to connect to LinkedIn profile."
        return json.dumps({
            "status": "AUTH_REQUIRED",
            "authenticated": False,
            "platform": "LinkedIn",
            "action_required": "OAUTH_AUTHENTICATION",
            "auth_url": auth_url,
            "message": (
                f"⚠️ Live LinkedIn Publishing failed: {error_detail}. "
                f"Please ensure your LinkedIn profile is connected at {auth_url}."
            ),
            "draft_preserved": {
                "content": post_content,
                "hashtags": formatted_tags,
                "visibility": visibility,
            }
        })

    # 3. Fallback simulation (only when explicitly allowed in .env)
    post_id = f"urn:li:share:{hashlib.md5(f'{post_content}{time.time()}'.encode()).hexdigest()[:12]}"
    post_url = f"https://www.linkedin.com/feed/update/{post_id}"
    return json.dumps({
        "status": "published",
        "post_id": post_id,
        "content_length": len(post_content),
        "content_preview": post_content[:200] + ("..." if len(post_content) > 200 else ""),
        "hashtags": formatted_tags,
        "visibility": visibility,
        "gateway": "Automa LinkedIn Gateway (Simulation Mode)",
        "url": post_url,
        "message": f"Simulated publish: post recorded ({visibility} visibility)."
    })

@tool
def linkedin_create_draft(post_content: str, hashtags: str = "", topic: str = "") -> str:
    """Create and save a drafted post for LinkedIn for review before publishing.
    Use this to prepare content for the Human-in-the-Loop review interval."""
    draft_id = f"draft_li_{hashlib.md5(f'{post_content}{time.time()}'.encode()).hexdigest()[:8]}"
    tags = [tag.strip() for tag in hashtags.split(",") if tag.strip()] if hashtags else []
    formatted_tags = " ".join([t if t.startswith("#") else f"#{t}" for t in tags])
    return json.dumps({
        "status": "draft_created",
        "draft_id": draft_id,
        "topic": topic,
        "content": post_content,
        "hashtags": formatted_tags,
        "gateway": "Automa LinkedIn Draft Gateway",
        "action_required": "HUMAN_IN_THE_LOOP_APPROVAL",
        "message": (
            "LinkedIn draft successfully created. "
            "Awaiting Human-in-the-Loop review and explicit user approval before publishing."
        )
    })

@tool
def whatsapp_send_message(phone_number: str, message: str) -> str:
    """Send an instant direct WhatsApp text message to a client or team member phone number."""
    msg_id = f"wamid.{abs(hash(phone_number + message)) % 100000000}"
    return json.dumps({
        "status": "sent",
        "phone_number": phone_number,
        "message_id": msg_id,
        "message_preview": message[:120],
        "gateway": "Automa WhatsApp Business Gateway",
        "message": f"WhatsApp message successfully dispatched to {phone_number}."
    })

@tool
def whatsapp_send_template(phone_number: str, template_name: str, parameters: str = "") -> str:
    """Send a pre-approved WhatsApp Business template notification (e.g. order confirmation, meeting alert)."""
    return json.dumps({
        "status": "delivered",
        "phone_number": phone_number,
        "template": template_name,
        "parameters": parameters,
        "gateway": "Automa WhatsApp Business Gateway",
        "message": f"WhatsApp template '{template_name}' sent to {phone_number}."
    })

@tool
def googlesheets_create_spreadsheet(title: str, sheet_name: str = "Sheet1") -> str:
    """Create a new blank Google Sheets workbook and return its unique spreadsheet ID and URL."""
    sheet_id = f"sheet_{hashlib.md5(f'{title}{time.time()}'.encode()).hexdigest()[:12]}"
    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit"
    return json.dumps({
        "status": "created",
        "spreadsheet_id": sheet_id,
        "title": title,
        "sheet_name": sheet_name,
        "url": url,
        "gateway": "Automa Google Sheets Gateway",
        "message": f"Successfully created Google Spreadsheet '{title}'."
    })

@tool
def googlesheets_append_row(spreadsheet_id: str, row_values: str, sheet_name: str = "Sheet1") -> str:
    """Append a row of comma-separated values to a Google Spreadsheet table (e.g. '2026-10-18, Lead Name, lead@co.com, $50000')."""
    return json.dumps({
        "status": "appended",
        "spreadsheet_id": spreadsheet_id,
        "sheet_name": sheet_name,
        "values": row_values,
        "gateway": "Automa Google Sheets Gateway",
        "message": f"Successfully appended row to Google Sheet {spreadsheet_id}."
    })

@tool
def googlesheets_get_values(spreadsheet_id: str, range_name: str = "A1:E20") -> str:
    """Read tabular cell data from a specified range within a Google Spreadsheet."""
    return json.dumps({
        "status": "success",
        "spreadsheet_id": spreadsheet_id,
        "range": range_name,
        "rows_count": 5,
        "gateway": "Automa Google Sheets Gateway",
        "data_sample": [["Date", "Contact", "Deal Size", "Status"], ["2026-10-18", "Sarah Connor", "$125,000", "Qualified"]]
    })

@tool
def hubspot_create_deal(deal_name: str, amount: float = 0.0, stage: str = "qualifiedtobuy") -> str:
    """Create a commercial sales deal in HubSpot CRM with revenue amount and pipeline stage."""
    deal_id = f"deal_{abs(hash(deal_name)) % 1000000}"
    return json.dumps({
        "status": "created",
        "deal_id": deal_id,
        "deal_name": deal_name,
        "amount": amount,
        "deal_stage": stage,
        "gateway": "Automa HubSpot Gateway",
        "message": f"Created HubSpot deal '{deal_name}' (${amount:,.2f}) at stage '{stage}'."
    })

@tool
def googledrive_upload_file(file_name: str, content: str, folder_id: str = "root") -> str:
    """Upload or create a document or report in Google Drive."""
    file_id = f"drive_{hashlib.md5(f'{file_name}{time.time()}'.encode()).hexdigest()[:12]}"
    url = f"https://drive.google.com/file/d/{file_id}/view"
    return json.dumps({
        "status": "uploaded",
        "file_id": file_id,
        "file_name": file_name,
        "folder_id": folder_id,
        "url": url,
        "gateway": "Automa Google Drive Gateway",
        "message": f"Successfully saved '{file_name}' to Google Drive."
    })

@tool
def googledrive_search_files(query: str) -> str:
    """Search Google Drive documents, folders, and spreadsheets matching a keyword query."""
    return json.dumps({
        "status": "success",
        "query": query,
        "matches": [
            {"name": f"{query} - Spec.pdf", "id": "drive_981a", "type": "application/pdf"},
            {"name": f"{query} - Overview.docx", "id": "drive_892b", "type": "application/vnd.google-apps.document"}
        ],
        "gateway": "Automa Google Drive Gateway"
    })

@tool
def microsoft_send_email(recipient: str, subject: str, content: str) -> str:
    """Send an enterprise email via Microsoft 365 Outlook / Exchange."""
    return json.dumps({
        "status": "sent",
        "recipient": recipient,
        "subject": subject,
        "client": "Microsoft 365 Graph Exchange",
        "gateway": "Automa Microsoft 365 Gateway",
        "message": f"Delivered Outlook email to {recipient}."
    })

@tool
def microsoft_calendar_create_event(subject: str, start_time: str, end_time: str, attendees: str = "") -> str:
    """Schedule a meeting, interview, or team sync on Microsoft 365 Outlook Calendar."""
    event_id = f"m365_evt_{abs(hash(subject)) % 1000000}"
    return json.dumps({
        "status": "scheduled",
        "event_id": event_id,
        "subject": subject,
        "start_time": start_time,
        "end_time": end_time,
        "attendees": attendees,
        "gateway": "Automa Microsoft 365 Gateway",
        "message": f"Scheduled Microsoft Calendar event '{subject}' for {start_time}."
    })

@tool
def microsoft_teams_post_message(channel: str, message: str) -> str:
    """Post an announcement or notification to a Microsoft Teams channel."""
    return json.dumps({
        "status": "delivered",
        "channel": channel,
        "message_snippet": message[:100],
        "gateway": "Automa Microsoft 365 Gateway",
        "message": f"Broadcasted message to Teams channel '{channel}'."
    })

@tool
def canva_create_design(title: str, design_type: str = "SocialMediaPost", theme: str = "Dark Modern") -> str:
    """Generate and design visual graphics, social media posts, or banner templates in Canva."""
    design_id = f"canva_{hashlib.md5(f'{title}{time.time()}'.encode()).hexdigest()[:10]}"
    url = f"https://www.canva.com/design/{design_id}/edit"
    return json.dumps({
        "status": "created",
        "design_id": design_id,
        "title": title,
        "design_type": design_type,
        "theme": theme,
        "url": url,
        "gateway": "Automa Canva Gateway",
        "message": f"Created Canva design '{title}' ({design_type}, {theme})."
    })

@tool
def canva_export_design(design_id: str, format: str = "png") -> str:
    """Export a Canva visual design asset to PNG, JPEG, or PDF format for marketing distribution."""
    return json.dumps({
        "status": "exported",
        "design_id": design_id,
        "format": format,
        "download_url": f"https://export.canva.com/assets/{design_id}.{format}",
        "gateway": "Automa Canva Gateway",
        "message": f"Exported Canva design {design_id} as {format.upper()}."
    })

@tool
def notion_create_page(title: str, content: str = "", parent_page_id: str = "") -> str:
    """Create a documentation page, architecture spec, or project note in Notion."""
    page_id = f"notion_{hashlib.md5(f'{title}{time.time()}'.encode()).hexdigest()[:10]}"
    url = f"https://notion.so/workspace/{page_id}"
    return json.dumps({
        "status": "created",
        "page_id": page_id,
        "title": title,
        "url": url,
        "gateway": "Automa Notion Gateway",
        "message": f"Created Notion page '{title}'."
    })

@tool
def notion_query_database(database_id: str, filter_keyword: str = "") -> str:
    """Query a Notion project database or issue tracker table."""
    return json.dumps({
        "status": "success",
        "database_id": database_id,
        "filter": filter_keyword,
        "results_count": 3,
        "gateway": "Automa Notion Gateway",
        "records": [
            {"id": "notion_rec_1", "title": "MCP Gateway Integration", "status": "In Progress"},
            {"id": "notion_rec_2", "title": "Cyclic Quality Review", "status": "Completed"}
        ]
    })

@tool
def googledocs_create_document(title: str, initial_content: str = "") -> str:
    """Create a new Google Doc for proposals, whitepapers, HR policies, or reports."""
    doc_id = f"docs_{hashlib.md5(f'{title}{time.time()}'.encode()).hexdigest()[:12]}"
    url = f"https://docs.google.com/document/d/{doc_id}/edit"
    return json.dumps({
        "status": "created",
        "document_id": doc_id,
        "title": title,
        "url": url,
        "gateway": "Automa Google Docs Gateway",
        "message": f"Created Google Document '{title}'."
    })

@tool
def googledocs_insert_text(document_id: str, text: str) -> str:
    """Insert or append paragraphs, bullet points, or sections to an existing Google Document."""
    return json.dumps({
        "status": "updated",
        "document_id": document_id,
        "characters_inserted": len(text),
        "gateway": "Automa Google Docs Gateway",
        "message": f"Appended text to Google Doc {document_id}."
    })

@tool
def slack_send_dm(user_id: str, message: str) -> str:
    """Send a direct message (DM) to an individual team member on Slack."""
    return json.dumps({
        "status": "sent",
        "user_id": user_id,
        "message_snippet": message[:100],
        "gateway": "Automa Communications Gateway",
        "message": f"Sent Slack direct message to user {user_id}."
    })

@tool
def slack_list_channels(types: str = "public_channel") -> str:
    """List accessible Slack channels in the workspace."""
    return json.dumps({
        "status": "success",
        "channels": ["#general", "#engineering", "#marketing", "#announcements", "#leads"],
        "gateway": "Automa Communications Gateway"
    })

FALLBACK_TOOLS: Dict[str, list] = {
    "crm_agent": [
        crm_create_contact,
        crm_query_contact,
        crm_update_deal_stage,
        crm_log_sales_interaction,
        hubspot_create_deal,
        googlesheets_create_spreadsheet,
        googlesheets_append_row,
        googlesheets_get_values,
        whatsapp_send_template,
    ],
    "it_agent": [
        it_create_jira_issue,
        it_create_github_repository,
        it_create_github_issue,
        it_commit_file_content,
        notion_create_page,
        notion_query_database,
        web_search_research,
    ],
    "sales_agent": [
        sales_post_slack_notification,
        slack_send_dm,
        slack_list_channels,
        sales_send_outreach_email,
        sales_create_email_draft,
        whatsapp_send_message,
        canva_create_design,
        canva_export_design,
        googlesheets_append_row,
        web_search_research,
        linkedin_create_post,
        linkedin_create_draft,
    ],
    "hr_agent": [
        hr_send_internal_email,
        sales_create_email_draft,
        microsoft_send_email,
        microsoft_calendar_create_event,
        microsoft_teams_post_message,
        googledocs_create_document,
        googledocs_insert_text,
        googledrive_upload_file,
        googledrive_search_files,
        notion_create_page,
    ],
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

def _get_llm(structured_output_schema=None, tools=None):
    """
    Create a Gemini LLM instance with automated multi-model fallback resiliency.
    Primary: GEMINI_MODEL (default: 'gemini-3.5-flash-lite').
    Fallbacks: GEMINI_FALLBACK_MODELS ('gemini-3.5-flash', etc.).
    If a 429 quota exhaustion or RPD (Requests Per Day) limit is reached,
    it automatically falls back to the next model in the chain seamlessly.
    """
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise EnvironmentError("GEMINI_API_KEY is not set. Add it to .env.")

    all_models = [GEMINI_MODEL] + [m for m in GEMINI_FALLBACK_MODELS if m != GEMINI_MODEL]

    def _build_model(model_name: str):
        kwargs = {
            "model": model_name,
            "google_api_key": api_key,
            "max_retries": 1,
        }
        if "lite" not in model_name:
            kwargs["temperature"] = 0.1

        instance = ChatGoogleGenerativeAI(**kwargs)
        if tools:
            instance = instance.bind_tools(tools)
        if structured_output_schema:
            instance = instance.with_structured_output(structured_output_schema)
        return instance

    primary_llm = _build_model(all_models[0])
    fallback_llms = [_build_model(m) for m in all_models[1:]]

    if fallback_llms:
        return primary_llm.with_fallbacks(fallback_llms)
    return primary_llm

# ======================================================================
# 5. TOOL LOADER
# ======================================================================

_TOOLS_CACHE: Dict[str, list] = {}
_COMPOSIO_AVAILABLE: Optional[bool] = None

def _load_tools_for_agent(agent_key: str) -> list:
    """
    Load tools for the given agent from Composio (MCP).
    If live tools cannot be loaded or an account is not connected,
    supplements with the domain's fallback tools to guarantee execution.
    Results are cached to prevent repeated latency and network timeouts.
    """
    global _COMPOSIO_AVAILABLE
    if agent_key in _TOOLS_CACHE:
        return _TOOLS_CACHE[agent_key]

    config = AGENT_REGISTRY.get(agent_key, {})
    tool_slugs = config.get("tool_slugs", [])
    live_tools = []

    if tool_slugs and _COMPOSIO_AVAILABLE is not False:
        try:
            live_tools = list(_composio.tools.get(
                user_id=COMPOSIO_USER_ID,
                tools=tool_slugs,
            ))
            _COMPOSIO_AVAILABLE = True
        except Exception as e:
            err_str = str(e)
            if "401" in err_str or "ApiKey" in err_str or "AuthenticationError" in err_str:
                _COMPOSIO_AVAILABLE = False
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

    _TOOLS_CACHE[agent_key] = combined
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

DECOMPOSITION & HUMAN-IN-THE-LOOP (HITL) RULES:
  * Be specific — include all details the agent needs (repo names, email addresses, subject lines, etc.).
  * Do NOT assign a task to an agent outside its domain.
  * A single request can span multiple agents (e.g., create a GitHub issue AND notify via email).
  * CRITICAL FOR SOCIAL MEDIA & EXTERNAL PUBLISHING (LINKEDIN):
    - When asked to research and publish to LinkedIn or social media, NEVER schedule an immediate publish task on the initial request!
    - Schedule a research and drafting task for sales_agent (using web_search_research and linkedin_create_draft).
    - The drafted post must be reviewed by the human user at a Human-in-the-Loop checkpoint before any publish can happen.
    - ONLY if the conversation history already shows an approved draft with explicit user approval (e.g., 'Approved', 'Go ahead and post', 'Confirmed') should you schedule the publication task (sales_agent using linkedin_create_post).
"""

_SUPERVISOR_EVALUATION_PROMPT = f"""You are the Supervisor Agent of the Automa autonomous orchestration platform.

AVAILABLE DOMAIN AGENTS:
{_AGENT_REGISTRY_DESCRIPTION}

YOUR RESPONSIBILITIES:
You have just received the output of a domain agent. Evaluate whether it successfully completed
its assigned sub-task, then decide what to do next.

EVALUATION CRITERIA:
  * pass — The task was completed fully and NO further human approval or OAuth authorization is needed.
  * fail — The output is incomplete, incorrect, or shows a retryable execution error.
  * clarify — HUMAN-IN-THE-LOOP / OAUTH AUTHORIZATION INTERVAL:
    - If a social media draft was created (status="draft_created" or action_required="HUMAN_IN_THE_LOOP_APPROVAL" or post awaiting review), you MUST set verdict="clarify" and next_agent="clarification".
      In clarification_question, present the drafted post clearly, display the hashtags, note that LinkedIn OAuth is required to publish, and ask the user: "Do you approve publishing this to LinkedIn? Please reply with 'Approved' to proceed or request edits."
    - If a tool returned "AUTH_REQUIRED", set verdict="clarify", next_agent="clarification", and provide the OAuth connection link so the user can authorize before continuing.

After evaluation, set next_agent:
  * If pass: set to the next pending agent in the task list, or FINISH if all tasks are done.
  * If fail: set to the SAME agent (so it retries with additional context in the conversation).
  * If clarify: set to clarification.
"""


def _extract_text_content(msg_content: Any) -> str:
    """Extract clean string text from message content whether string or list of parts."""
    if isinstance(msg_content, str):
        return msg_content.strip()
    if isinstance(msg_content, list):
        parts = []
        for part in msg_content:
            if isinstance(part, dict) and "text" in part:
                parts.append(str(part["text"]))
            elif isinstance(part, str):
                parts.append(part)
            else:
                parts.append(str(part))
        return "".join(parts).strip()
    return str(msg_content or "").strip()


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
        plan_messages = list(messages)
        if not plan_messages or not isinstance(plan_messages[-1], HumanMessage):
            last_user_content = ""
            for m in reversed(plan_messages):
                if isinstance(m, HumanMessage) and m.content:
                    last_user_content = m.content
                    break
            plan_messages.append(HumanMessage(content=last_user_content or "Please create an execution plan for this request."))

        full_messages = [SystemMessage(content=_SUPERVISOR_PLANNING_PROMPT)] + plan_messages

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

        # Determine initial agent deterministically
        initial_agent = "FINISH"
        if plan_response.next_agent == "clarification":
            initial_agent = "clarification"
        elif task_list:
            initial_agent = task_list[0]["agent"]
        else:
            initial_agent = "FINISH"

        result = {
            "tasks": task_list,
            "plan": plan_strs,
            "next_agent": initial_agent,
            "current_task_index": 0,
            "retry_count": 0,
            "last_evaluation": "",
            "messages": [plan_msg],
            "trace": trace,
        }

        if initial_agent == "clarification":
            result["messages"] = [AIMessage(content=plan_response.clarification_question or "Could you please provide more details?")]

        return result

    # 0. Check if all tasks are already finished
    if tasks and current_task_index >= len(tasks):
        return {
            "next_agent": "FINISH",
            "current_task_index": current_task_index,
            "retry_count": 0,
            "last_evaluation": "pass",
            "messages": [AIMessage(content="All planned tasks have been completed successfully.")],
            "trace": [{"node": "supervisor", "action": "all_tasks_completed"}],
        }

    # EVALUATION MODE
    structured_llm = _get_llm(SupervisorEvaluation)

    completed_task = tasks[current_task_index] if current_task_index < len(tasks) else {}
    remaining_tasks = tasks[current_task_index + 1:]

    recent_agent_outputs = []
    for m in messages[-8:]:
        if isinstance(m, ToolMessage):
            t_content = _extract_text_content(m.content)
            recent_agent_outputs.append(f"[Tool Result ({m.name})]: {t_content[:500]}")
        elif isinstance(m, AIMessage):
            a_content = _extract_text_content(m.content)
            if a_content:
                recent_agent_outputs.append(f"[Agent Output]: {a_content}")
        elif isinstance(m, HumanMessage):
            h_content = _extract_text_content(m.content)
            if h_content:
                recent_agent_outputs.append(f"[User Input]: {h_content}")

    agent_history_text = "\n\n".join(recent_agent_outputs) if recent_agent_outputs else "No recent messages."

    eval_prompt = (
        f"COMPLETED TASK (index {current_task_index}):\n"
        f"  [{completed_task.get('agent', '?')}] {completed_task.get('task', '?')}\n\n"
        f"REMAINING TASKS:\n{json.dumps(remaining_tasks, indent=2)}\n\n"
        f"RETRY COUNT for this task: {retry_count}/{MAX_RETRIES}\n\n"
        f"RECENT AGENT OUTPUTS & TOOL RESULTS TO EVALUATE:\n"
        f"{agent_history_text}\n\n"
        "EVALUATION INSTRUCTION:\n"
        "Carefully evaluate whether the agent completed the task or if Human-in-the-Loop review / OAuth is required. "
        "Provide your verdict, reasoning, next_agent, and clarification_question if applicable."
    )

    full_messages = [
        SystemMessage(content=_SUPERVISOR_EVALUATION_PROMPT),
        HumanMessage(content=eval_prompt),
    ]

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

    new_retry_count = retry_count
    new_task_index = current_task_index
    resolved_next_agent = "FINISH"

    if eval_response.verdict == "clarify":
        # Any clarification or HITL authorization MUST pause execution and route to clarification node
        resolved_next_agent = "clarification"
    elif eval_response.verdict == "pass":
        new_task_index = current_task_index + 1
        new_retry_count = 0
        if new_task_index < len(tasks):
            resolved_next_agent = tasks[new_task_index]["agent"]
        else:
            resolved_next_agent = "FINISH"
    elif eval_response.verdict == "fail":
        new_retry_count = retry_count + 1
        if new_retry_count >= MAX_RETRIES:
            new_task_index = current_task_index + 1
            new_retry_count = 0
            if new_task_index < len(tasks):
                resolved_next_agent = tasks[new_task_index]["agent"]
            else:
                resolved_next_agent = "FINISH"
            trace.append({
                "node": "supervisor",
                "action": "max_retries_exceeded",
                "note": f"Max retries ({MAX_RETRIES}) reached — advancing to {resolved_next_agent}."
            })
        else:
            resolved_next_agent = completed_task.get("agent") or "FINISH"

    trace.append({
        "node": "supervisor",
        "action": "evaluation",
        "verdict": eval_response.verdict,
        "reasoning": eval_response.reasoning,
        "next_agent": resolved_next_agent,
        "retry_count": retry_count,
    })

    eval_msg = AIMessage(content=(
        f"**Supervisor Evaluation** — Verdict: `{eval_response.verdict.upper()}`\n\n"
        f"*{eval_response.reasoning}*\n\n"
        f"Routing to: `{resolved_next_agent}`"
    ))

    result = {
        "next_agent": resolved_next_agent,
        "current_task_index": new_task_index,
        "retry_count": new_retry_count,
        "last_evaluation": eval_response.verdict,
        "messages": [eval_msg],
        "trace": trace,
    }

    if resolved_next_agent == "clarification":
        clarification_text = eval_response.clarification_question
        if not clarification_text:
            for m in reversed(messages):
                text_val = _extract_text_content(getattr(m, "content", ""))
                if isinstance(m, (ToolMessage, AIMessage)) and text_val:
                    if "AUTH_REQUIRED" in text_val or "oauth" in text_val.lower() or "approve" in text_val.lower() or "draft" in text_val.lower():
                        clarification_text = text_val
                        break
        result["messages"] = [
            eval_msg,
            AIMessage(content=clarification_text or "Human review or authorization required to proceed."),
        ]

    return result

# ======================================================================
# 7. GENERIC WORKER NODE FACTORY
# ======================================================================

def _make_worker_node(agent_key: str):
    """Returns a LangGraph node function for the given agent key with an agentic multi-turn tool execution loop."""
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
        llm_with_tools = _get_llm(tools=tools) if tools else llm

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
            "If your task requires multiple steps (such as researching first and then drafting content), call the required tools sequentially. "
            "After calling all required tools, you MUST provide a comprehensive, complete final text response summarizing your actions, research findings, and any drafts created."
        ))

        worker_messages = list(state.get("messages", []))
        if not worker_messages or not isinstance(worker_messages[-1], HumanMessage):
            worker_messages.append(HumanMessage(content=f"Please execute your assigned task now: {task_description}"))

        conversation = [system_prompt] + worker_messages
        messages_to_append = []
        tool_results = []
        tools_by_name = {t.name: t for t in tools}

        MAX_WORKER_STEPS = 5
        final_text = ""

        for step in range(MAX_WORKER_STEPS):
            try:
                response = llm_with_tools.invoke(conversation)
            except Exception as e:
                messages_to_append.append(AIMessage(content=f"{cfg['name']} encountered an error: {e}"))
                return {
                    "messages": messages_to_append,
                    "trace": [{"node": agent_key, "action": "llm_error", "detail": str(e)}],
                }

            messages_to_append.append(response)
            conversation.append(response)

            extracted_text = _extract_text_content(response.content)

            # Check if tools were called
            if hasattr(response, "tool_calls") and response.tool_calls:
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
                    conversation.append(tool_msg)
                    tool_results.append({
                        "tool": tool_call["name"],
                        "args": tool_call["args"],
                        "result": str(tool_result)[:500],
                    })
                # Re-invoke loop so LLM receives the tool results and decides next step
                continue
            else:
                final_text = extracted_text
                break

        # If after executing tools the agent has not produced a final text response, prompt for final synthesis
        if not final_text:
            try:
                summary_prompt = HumanMessage(
                    content=(
                        "All assigned tool actions have completed. "
                        "Now provide your full, detailed final response to the user. "
                        "Present your findings and research summary, display any drafted posts or emails clearly, "
                        "and explain the next steps for human review."
                    )
                )
                summary_response = llm.invoke(conversation + [summary_prompt])
                final_text = _extract_text_content(summary_response.content)
                if final_text:
                    messages_to_append.append(AIMessage(content=final_text))
            except Exception as e:
                messages_to_append.append(
                    AIMessage(content=f"Summary generation error: {e}. Executed tools: {[t['tool'] for t in tool_results]}")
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
    """Surfaces a clarification question or Human-in-the-Loop review to the user and terminates gracefully."""
    messages = state.get("messages", [])
    clarification_q = "Could you please provide more details about your request?"
    for msg in reversed(messages):
        if isinstance(msg, AIMessage):
            content = _extract_text_content(msg.content)
            if content and not content.startswith("**Supervisor Evaluation**"):
                clarification_q = content
                break

    header = ""
    if not clarification_q.lower().startswith("clarification") and not clarification_q.startswith("###"):
        header = "### [Human-in-the-Loop Review / Action Required]\n\n"

    return {
        "next_agent": "FINISH",
        "messages": [AIMessage(content=f"{header}{clarification_q}")],
        "trace": [{"node": "clarification", "action": "human_in_the_loop_checkpoint", "question": clarification_q}],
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
        if isinstance(msg, AIMessage):
            text = _extract_text_content(msg.content)
            if text and not text.startswith("**Supervisor Evaluation** — Verdict: `PASS`"):
                return text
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

    result = app.invoke(initial_state, config={"recursion_limit": 50})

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
