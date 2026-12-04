"""The shared AgentState contract for the engine-oriented graph."""

from typing import Annotated, Dict, List, Literal, Optional

from langchain_core.messages import BaseMessage
from typing_extensions import TypedDict

from engine.graph.schemas import AgentDescriptor, Budget, Plan, StepResult


def _as_mapping(value):
    """Return a dict view of a reducer value without mutating it."""

    return value if isinstance(value, dict) else {}


def merge_step_results(
    left: Optional[Dict[str, StepResult]],
    right: Optional[Dict[str, StepResult]],
) -> Dict[str, StepResult]:
    """Merge step results by ``step_id``; later values win on conflicts."""

    return {**_as_mapping(left), **_as_mapping(right)}


def merge_attempts(
    left: Optional[Dict[str, int]],
    right: Optional[Dict[str, int]],
) -> Dict[str, int]:
    """Merge per-step attempt counters; later values win on conflicts."""

    return {**_as_mapping(left), **_as_mapping(right)}


def merge_review_feedback(
    left: Optional[Dict[str, str]],
    right: Optional[Dict[str, str]],
) -> Dict[str, str]:
    """Merge per-step review feedback; later values win on conflicts."""

    return {**_as_mapping(left), **_as_mapping(right)}


class AgentState(TypedDict):
    session_id: str
    user_id: str
    messages: List[BaseMessage]
    roster: List[AgentDescriptor]
    plan: Optional[Plan]
    results: Annotated[Dict[str, StepResult], merge_step_results]
    attempts: Annotated[Dict[str, int], merge_attempts]
    review_feedback: Annotated[Dict[str, str], merge_review_feedback]
    current_step_ids: List[str]
    status: Literal[
        "ingested",
        "planning",
        "awaiting_clarification",
        "planned",
        "unsupported",
        "failed",
        "done",
    ]
    final_answer: Optional[str]
    budget: Budget
