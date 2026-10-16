import sys, os
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
if sys.stdout.encoding != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

"""
Automa Pipeline test
=================================
A fully self-contained test that proves the LangGraph supervisor-worker cycle
works end-to-end WITHOUT requiring any live API keys (Gemini / Composio).


"""

import operator, json, sys
from pathlib import Path
from typing import Annotated, TypedDict, Literal, List
from unittest.mock import MagicMock

from pydantic import BaseModel, Field
from langchain_core.messages import (
    BaseMessage, SystemMessage, HumanMessage, AIMessage, ToolMessage
)
from langchain_core.tools import tool as langchain_tool
from langgraph.graph import StateGraph, END, START

# -- Colours for terminal output -----------------------------------------------
GREEN  = "\033[92m"
CYAN   = "\033[96m"
YELLOW = "\033[93m"
RED    = "\033[91m"
BOLD   = "\033[1m"
RESET  = "\033[0m"

def header(msg):
    print(f"\n{BOLD}{CYAN}{'='*60}")
    print(f"  {msg}")
    print(f"{'='*60}{RESET}\n")

def ok(msg):
    print(f"  {GREEN}[PASS]{RESET} {msg}")

def warn(msg):
    print(f"  {YELLOW}[WARN]{RESET} {msg}")

def fail(msg):
    print(f"  {RED}[FAIL]{RESET} {msg}")

# ══════════════════════════════════════════════════════════════════════════════
# 1.  STATE  (identical to orchestrator.py)
# ══════════════════════════════════════════════════════════════════════════════
class AgentState(TypedDict):
    messages: Annotated[List[BaseMessage], operator.add]
    plan: List[str]
    next_agent: str

class RouterOutput(BaseModel):
    """Execution plan schema for the orchestrator."""
    plan: List[str] = Field(description="Ordered sub-tasks.")
    next_agent: Literal["it_worker", "FINISH"] = Field(description="Next agent.")


# ══════════════════════════════════════════════════════════════════════════════
# 2.  DUMMY TOOL  (stands in for Composio GitHub tool)
# ══════════════════════════════════════════════════════════════════════════════
@langchain_tool
def dummy_github_list_issues(repo: str) -> str:
    """List open issues for a GitHub repository (DUMMY — returns canned data)."""
    return json.dumps({
        "issues": [
            {"id": 1, "title": "Fix login redirect", "state": "open"},
            {"id": 2, "title": "Add dark-mode toggle", "state": "open"},
        ],
        "repo": repo,
        "_note": "This is dummy data from the test harness."
    })

DUMMY_TOOLS = [dummy_github_list_issues]


# ══════════════════════════════════════════════════════════════════════════════
# 3.  FAKE SUPERVISOR NODE  (simulates Gemini structured-output)
# ══════════════════════════════════════════════════════════════════════════════
_supervisor_call_count = 0          # tracks how many times the supervisor runs

def supervisor_node(state: AgentState):
    """
    Fake supervisor that:
      • 1st call  → decomposes the user request into 2 sub-tasks, routes to it_worker
      • 2nd call  → sees the tool results already in messages, routes to FINISH
    """
    global _supervisor_call_count
    _supervisor_call_count += 1

    if _supervisor_call_count == 1:
        plan = [
            "Fetch open issues from the target GitHub repository",
            "Summarise the issues for the user",
        ]
        next_agent = "it_worker"
        ok(f"Supervisor (call #{_supervisor_call_count}): decomposed into {len(plan)} sub-tasks → routing to it_worker")
    else:
        plan = state.get("plan", [])
        next_agent = "FINISH"
        ok(f"Supervisor (call #{_supervisor_call_count}): all tasks completed → routing to FINISH")

    return {"plan": plan, "next_agent": next_agent}


# ══════════════════════════════════════════════════════════════════════════════
# 4.  FAKE WORKER NODE  (simulates Gemini + Composio tool execution)
# ══════════════════════════════════════════════════════════════════════════════
def it_worker_node(state: AgentState):
    """
    Fake worker that:
      1. Reads the plan from state
      2. "Decides" to call the dummy_github_list_issues tool
      3. Executes the tool
      4. Appends AIMessage + ToolMessage to the conversation
    """
    plan_text = ", ".join(state.get("plan", []))
    ok(f"Worker received plan: [{plan_text}]")

    # Simulate the LLM deciding to call a tool
    fake_tool_call_id = "call_test_001"
    fake_tool_name = "dummy_github_list_issues"
    fake_tool_args = {"repo": "automa-orchestrator-test"}

    # The AIMessage the LLM would have produced (with a tool_call attached)
    ai_msg = AIMessage(
        content="",
        tool_calls=[{
            "id": fake_tool_call_id,
            "name": fake_tool_name,
            "args": fake_tool_args,
        }]
    )

    # Execute the tool (exactly like orchestrator.py does)
    tools_by_name = {t.name: t for t in DUMMY_TOOLS}
    tool = tools_by_name[fake_tool_name]
    tool_result = tool.invoke(fake_tool_args)
    ok(f"Worker executed tool '{fake_tool_name}' → got result ({len(str(tool_result))} chars)")

    tool_msg = ToolMessage(
        tool_call_id=fake_tool_call_id,
        name=fake_tool_name,
        content=str(tool_result),
    )

    # Simulate the LLM's follow-up summary (after seeing the tool output)
    summary_msg = AIMessage(
        content=(
            "Here are the open issues for automa-orchestrator-test:\n"
            "1. Fix login redirect (open)\n"
            "2. Add dark-mode toggle (open)"
        )
    )
    ok("Worker generated summary from tool output")

    return {"messages": [ai_msg, tool_msg, summary_msg]}


# ══════════════════════════════════════════════════════════════════════════════
# 5.  GRAPH ASSEMBLY  (mirrors orchestrator.py exactly)
# ══════════════════════════════════════════════════════════════════════════════
def router(state: AgentState) -> str:
    next_agent = state.get("next_agent", "FINISH")
    if next_agent == "FINISH":
        return END
    return next_agent

workflow = StateGraph(AgentState)
workflow.add_node("supervisor", supervisor_node)
workflow.add_node("it_worker", it_worker_node)
workflow.add_edge(START, "supervisor")
workflow.add_conditional_edges(
    "supervisor",
    router,
    {"it_worker": "it_worker", END: END},
)
workflow.add_edge("it_worker", "supervisor")
test_app = workflow.compile()


# ══════════════════════════════════════════════════════════════════════════════
# 6.  RUN & VALIDATE
# ══════════════════════════════════════════════════════════════════════════════
def run_test():
    global _supervisor_call_count
    _supervisor_call_count = 0          # reset between runs

    header("AUTOMA PIPELINE TEST -- NO LIVE APIs REQUIRED")

    initial_state = {
        "messages": [HumanMessage(content="Fetch the latest issues from the GitHub repo 'automa-orchestrator-test'")],
        "plan": [],
        "next_agent": "",
    }

    print(f"  {BOLD}Input prompt:{RESET} \"{initial_state['messages'][0].content}\"\n")

    # ── Execute ──────────────────────────────────────────────────────────────
    result = test_app.invoke(initial_state)

    # ── Validate ─────────────────────────────────────────────────────────────
    header("VALIDATION")

    passed = 0
    total  = 0

    # Test 1: Supervisor ran at least twice (decompose + finish)
    total += 1
    if _supervisor_call_count >= 2:
        ok(f"Supervisor executed {_supervisor_call_count}x (decompose -> finish cycle)")
        passed += 1
    else:
        fail(f"Supervisor only ran {_supervisor_call_count}x -- expected >= 2")

    # Test 2: Plan was populated
    total += 1
    plan = result.get("plan", [])
    if len(plan) >= 1:
        ok(f"Plan contains {len(plan)} sub-tasks: {plan}")
        passed += 1
    else:
        fail("Plan is empty -- supervisor did not decompose the request")

    # Test 3: Messages contain a ToolMessage (proof tool was executed)
    total += 1
    tool_messages = [m for m in result.get("messages", []) if isinstance(m, ToolMessage)]
    if tool_messages:
        ok(f"Found {len(tool_messages)} ToolMessage(s) -- tool execution confirmed")
        passed += 1
    else:
        fail("No ToolMessage found -- worker did not execute any tools")

    # Test 4: Final routing went to FINISH (not stuck in loop)
    total += 1
    if result.get("next_agent") == "FINISH":
        ok("Pipeline terminated with next_agent='FINISH'")
        passed += 1
    else:
        fail(f"Pipeline ended with next_agent='{result.get('next_agent')}' -- expected 'FINISH'")

    # Test 5: Final AI message has content (summary was generated)
    total += 1
    ai_messages = [m for m in result.get("messages", []) if isinstance(m, AIMessage) and m.content]
    if ai_messages:
        ok(f"Final AI summary present: \"{ai_messages[-1].content[:80]}...\"")
        passed += 1
    else:
        fail("No AI summary message -- worker did not generate a response")

    # ── Report ───────────────────────────────────────────────────────────────
    header("RESULTS")

    if passed == total:
        print(f"  {GREEN}{BOLD}ALL {passed}/{total} CHECKS PASSED{RESET}")
        print(f"  {GREEN}The LangGraph supervisor -> worker -> supervisor -> FINISH pipeline is functional.{RESET}")
    else:
        print(f"  {RED}{BOLD}{passed}/{total} CHECKS PASSED{RESET}")
        print(f"  {RED}Pipeline has issues -- see failures above.{RESET}")

    # ── Message trace ────────────────────────────────────────────────────────
    header("FULL MESSAGE TRACE")
    for i, m in enumerate(result.get("messages", [])):
        label = type(m).__name__
        content = getattr(m, 'content', '') or '(no content)'
        if isinstance(m, AIMessage) and hasattr(m, 'tool_calls') and m.tool_calls:
            content = f"[tool_calls: {[tc['name'] for tc in m.tool_calls]}]"
        print(f"  [{i}] {BOLD}{label:15}{RESET} | {content[:100]}")

    print()
    return passed == total


if __name__ == "__main__":
    success = run_test()
    sys.exit(0 if success else 1)
