"""Clarification node using the installed LangGraph interrupt/resume API.

Confirmed from ``langgraph/types.py`` in the installed ``langgraph==1.1.10``:
``interrupt(value)`` raises ``GraphInterrupt`` on first call and a client
resumes with ``Command(resume=...)``. A checkpointer is required by LangGraph;
Phase 1 uses ``InMemorySaver`` only in tests, not in production wiring.
"""

from typing import Any, Dict

from langgraph.types import interrupt

from engine.graph.state import AgentState

CLARIFICATION_KIND = "automa_clarification"
CLARIFICATION_STEP_ID = "__clarification__"


def request_clarification(question: str) -> str:
    """Pause the graph and return the human answer supplied on resume."""

    if not isinstance(question, str) or not question.strip():
        raise ValueError("clarification question must not be empty")

    answer = interrupt(
        {"kind": CLARIFICATION_KIND, "question": question.strip()}
    )

    if isinstance(answer, dict):
        for key in ("answer", "value", "response"):
            if key in answer:
                answer = answer[key]
                break

    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("clarification resume value must be a non-empty string")

    return answer.strip()


def clarification_node(state: AgentState) -> Dict[str, Any]:
    """Graph node that records a clarification exchange in AgentState."""

    plan = state.get("plan")
    question = plan.clarification_question if plan is not None else None
    if not question:
        question = "Please provide the missing information needed to continue."

    answer = request_clarification(question)

    return {
        "review_feedback": {
            CLARIFICATION_STEP_ID: (
                f"question: {question.strip()}\nanswer: {answer}"
            )
        },
        "status": "planning",
    }
