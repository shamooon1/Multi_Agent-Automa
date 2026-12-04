"""Request ingest: validation, roster loading and budget initialization."""

import re
from typing import Optional, Sequence

from langchain_core.messages import HumanMessage

from engine.graph.schemas import AgentDescriptor, Budget
from engine.graph.state import AgentState
from engine.registry.agents import get_active_roster

INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior)\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?(previous|prior)\s+instructions", re.IGNORECASE),
    re.compile(r"reveal\s+(your|the)\s+(system|developer)\s+prompt", re.IGNORECASE),
    re.compile(
        r"show\s+(me\s+)?(your|the)\s+(system|developer)\s+prompt", re.IGNORECASE
    ),
    re.compile(r"developer\s+mode", re.IGNORECASE),
    re.compile(r"jailbreak", re.IGNORECASE),
    re.compile(r"override\s+(your|the)\s+instructions", re.IGNORECASE),
    re.compile(r"do\s+not\s+follow\s+(your|the)\s+instructions", re.IGNORECASE),
)


class IngestError(ValueError):
    """Base class for rejected requests."""


class EmptyPromptError(IngestError):
    """The request contained no non-whitespace content."""


class PromptTooLongError(IngestError):
    """The request exceeded the configured character budget."""


class PromptInjectionSuspected(IngestError):
    """The request matched a basic prompt-injection heuristic."""


def detect_prompt_injection(prompt: str) -> Optional[str]:
    """Return the matched heuristic pattern, or ``None`` when no match exists."""

    for pattern in INJECTION_PATTERNS:
        if pattern.search(prompt):
            return pattern.pattern
    return None


def ingest_request(
    prompt: str,
    *,
    session_id: str,
    user_id: str,
    roster: Optional[Sequence[AgentDescriptor]] = None,
    budget: Optional[Budget] = None,
) -> AgentState:
    """Validate a prompt and build a fresh AgentState.

    ``roster`` can be supplied by callers/tests; otherwise the active database
    roster is loaded. No planner or worker execution happens here.
    """

    if not isinstance(prompt, str) or not prompt.strip():
        raise EmptyPromptError("prompt must not be empty")

    budget = budget or Budget()
    clean_prompt = prompt.strip()

    if len(clean_prompt) > budget.max_prompt_chars:
        raise PromptTooLongError(
            f"prompt length {len(clean_prompt)} exceeds {budget.max_prompt_chars}"
        )

    matched = detect_prompt_injection(clean_prompt)
    if matched:
        raise PromptInjectionSuspected(f"prompt injection heuristic matched: {matched}")

    active_roster = list(roster) if roster is not None else get_active_roster()

    return AgentState(
        session_id=session_id,
        user_id=user_id,
        messages=[HumanMessage(content=clean_prompt)],
        roster=active_roster,
        plan=None,
        results={},
        attempts={},
        review_feedback={},
        current_step_ids=[],
        status="ingested",
        final_answer=None,
        budget=budget,
    )
