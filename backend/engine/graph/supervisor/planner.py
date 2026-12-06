"""Supervisor planner with one validation-driven re-prompt."""

import json
import os
from typing import Any, List, Optional, Sequence

from langchain_core.messages import BaseMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import ValidationError

from engine.graph.schemas import AgentDescriptor, Budget, Plan, PlanningResult
from engine.graph.supervisor.prompts import build_planning_messages
from engine.graph.supervisor.validation import route_steps_by_toolkit, validate_plan

DEFAULT_PLANNER_MODEL = "gemini-3.5-flash-lite"


def resolve_planner_model() -> str:
    """Resolve the planner model without ever defaulting to a deprecated model.

    ``PLANNER_MODEL`` is the primary environment variable. ``GEMINI_MODEL`` is
    honored only as a backwards-compatible fallback for existing deployments.
    """

    return (
        os.getenv("PLANNER_MODEL")
        or os.getenv("GEMINI_MODEL")
        or DEFAULT_PLANNER_MODEL
    )


def build_structured_llm(
    model: Optional[str] = None,
    api_key: Optional[str] = None,
):
    """Build a Gemini LLM constrained to the Plan schema.

    The API key is intentionally not required at import time; the installed
    ``langchain-google-genai`` reads ``GEMINI_API_KEY`` when omitted. Model
    selection follows :func:`resolve_planner_model`: ``PLANNER_MODEL`` first,
    then legacy ``GEMINI_MODEL``, then the non-deprecated
    ``DEFAULT_PLANNER_MODEL``.
    """

    from engine.llm_fallbacks import with_model_fallbacks

    def build(name: str):
        kwargs: dict[str, Any] = {"model": name, "temperature": 0}
        if api_key:
            kwargs["api_key"] = api_key
        return ChatGoogleGenerativeAI(**kwargs).with_structured_output(
            Plan, method="json_schema"
        )

    return with_model_fallbacks(model or resolve_planner_model(), build)


def _coerce_plan(raw: Any) -> Plan:
    """Coerce a structured-output response into a Plan."""

    if isinstance(raw, Plan):
        return raw
    if isinstance(raw, dict):
        return Plan.model_validate(raw)
    if isinstance(raw, BaseMessage):
        return _coerce_plan(raw.content)
    if isinstance(raw, str):
        return Plan.model_validate(json.loads(raw))
    raise TypeError(f"unsupported structured output type: {type(raw).__name__}")


def _status_for(plan: Plan) -> PlanningResult.model_fields["status"].annotation:
    if plan.needs_clarification:
        return "awaiting_clarification"
    if not plan.steps and plan.unsupported_parts:
        return "unsupported"
    return "planned"


def plan_request(
    request_text: str,
    roster: Sequence[AgentDescriptor],
    *,
    llm: Optional[Any] = None,
    budget: Optional[Budget] = None,
) -> PlanningResult:
    """Plan a request, re-prompting once after validation failure.

    ``llm.invoke(messages)`` must return a ``Plan``, a mapping, a JSON string
    or an ``AIMessage`` carrying JSON. Tests inject a deterministic LLM so no
    network calls are required.
    """

    budget = budget or Budget()
    structured_llm = llm if llm is not None else build_structured_llm()
    errors: List[str] = []
    attempts = 0

    for attempts in range(1, budget.plan_attempts + 1):
        feedback = errors if attempts > 1 else ()
        messages: List[BaseMessage] = build_planning_messages(
            request_text, roster, feedback
        )

        try:
            plan = _coerce_plan(structured_llm.invoke(messages))
        except (ValidationError, ValueError, TypeError) as exc:
            errors.append(f"schema_validation:{exc}")
            continue

        notes = route_steps_by_toolkit(plan, roster)
        plan_errors = validate_plan(plan, roster, budget)
        if not plan_errors:
            return PlanningResult(
                ok=True,
                status=_status_for(plan),
                plan=plan,
                attempts=attempts,
                errors=[],
                notes=notes,
            )
        errors.extend(plan_errors)

    return PlanningResult(
        ok=False,
        status="failed",
        plan=None,
        attempts=attempts,
        errors=errors,
    )
