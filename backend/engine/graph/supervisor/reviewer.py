"""Deterministic result review with an optional structured LLM judge.

The deterministic checks are mandatory and run first. The optional judge may
only assess whether the recorded result satisfies the PlanStep; it never decides
whether a tool may run and it cannot bypass a failed deterministic check.
"""

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, ConfigDict, ValidationError

from engine.graph.schemas import PlanStep, StepResult

DEFAULT_REVIEW_MODEL = "gemini-3.5-flash-lite"
MAX_REVIEW_CONTEXT_CHARS = 5000
_DATA_KEY_RE = re.compile(r"(?:data|result)\.([A-Za-z_][A-Za-z0-9_.-]*)")
_BACKTICK_KEY_RE = re.compile(r"`([A-Za-z_][A-Za-z0-9_.-]*)`")


class JudgeDecision(BaseModel):
    """Structured output of the optional review model."""

    model_config = ConfigDict(extra="forbid")

    passed: bool
    feedback: str = ""


@dataclass(frozen=True)
class ReviewResult:
    """One deterministic-first review outcome."""

    passed: bool
    feedback: str = ""
    findings: Tuple[str, ...] = ()
    retryable: bool = False
    deterministic: bool = True

    @property
    def failed(self) -> bool:
        return not self.passed


def _validate_result(result: Any) -> StepResult:
    if isinstance(result, StepResult):
        return result
    return StepResult.model_validate(result)


def _has_data_key(data: Any, key: str) -> bool:
    current = data
    for part in key.split("."):
        if not isinstance(current, dict) or part not in current:
            return False
        current = current[part]
    return True


def required_data_keys(step: PlanStep) -> List[str]:
    """Collect explicit and criteria-declared result data keys."""

    keys = [key for key in (step.required_data_keys or []) if str(key).strip()]
    for criterion in step.success_criteria or []:
        text = str(criterion)
        keys.extend(_DATA_KEY_RE.findall(text))
        keys.extend(_BACKTICK_KEY_RE.findall(text))

    unique: List[str] = []
    seen = set()
    for key in keys:
        cleaned = str(key).strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            unique.append(cleaned)
    return unique


# An agent that "succeeds" by explaining it could not act did not do the
# step. Matching these phrases makes that a visible failure instead of a
# silent success that later steps build on. "Could not find any X" (an empty
# result) is deliberately not matched.
_INABILITY_RE = re.compile(
    r"tool limitation"
    r"|(?:do not|don't|does not|doesn't) have (?:the |a |an |any )?"
    r"(?:required |necessary |needed )?(?:tool|tools|access|permission|capabilit)"
    r"|no (?:available |suitable |appropriate )?tools? (?:is |are )?(?:available|to )"
    r"|(?:could not|couldn't|cannot|can't|unable to|not able to) "
    r"(?:be )?(?:automatically )?"
    r"(?:create|created|complete|completed|perform|performed|execute|executed|"
    r"send|sent|add|added|update|updated|write|written)\b",
    re.IGNORECASE,
)


def reported_inability(output: str) -> bool:
    return bool(_INABILITY_RE.search(output or ""))


def deterministic_review(step: PlanStep, result: Any) -> ReviewResult:
    """Run mandatory checks without calling any model or tool."""

    try:
        validated = _validate_result(result)
    except ValidationError as exc:
        return ReviewResult(
            passed=False,
            feedback=f"StepResult is invalid: {exc}",
            findings=("invalid_step_result",),
            retryable=True,
        )

    findings: List[str] = []
    if validated.status != "success":
        findings.append(
            f"status={validated.status}; expected a successful StepResult"
        )

    if validated.error:
        findings.append(f"unhandled_error:{validated.error}")

    for call in validated.tool_calls:
        if not call.success:
            detail = call.error or "no tool error detail"
            findings.append(f"tool_error:{call.tool_id}:{detail}")

    if validated.status == "success" and reported_inability(validated.output):
        findings.append(
            "agent_reported_inability: the agent said it could not do this "
            "step (missing tool, access or connection) instead of doing it"
        )

    for key in required_data_keys(step):
        if not _has_data_key(validated.data, key):
            findings.append(
                f"missing_required_data:{key}; include it in StepResult.data"
            )

    if findings:
        return ReviewResult(
            passed=False,
            feedback="; ".join(findings),
            findings=tuple(findings),
            # Missing contract data is semantic. A non-success result is assumed
            # to have already exhausted worker-level correction.
            retryable=validated.status == "success",
        )

    return ReviewResult(passed=True)


def build_judge_llm(
    model: Optional[str] = None,
    api_key: Optional[str] = None,
):
    """Build a Gemini judge constrained to :class:`JudgeDecision`."""

    from langchain_google_genai import ChatGoogleGenerativeAI

    from engine.llm_fallbacks import with_model_fallbacks

    primary = (
        model
        or os.getenv("REVIEW_MODEL")
        or os.getenv("WORKER_MODEL")
        or os.getenv("GEMINI_MODEL")
        or DEFAULT_REVIEW_MODEL
    )

    def build(name: str):
        kwargs: Dict[str, Any] = {"model": name, "temperature": 0}
        if api_key:
            kwargs["api_key"] = api_key
        return ChatGoogleGenerativeAI(**kwargs).with_structured_output(
            JudgeDecision, method="json_schema"
        )

    return with_model_fallbacks(primary, build)


def _trim(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    return value[: limit - 3] + "..."


def build_judge_messages(
    step: PlanStep,
    result: Any,
    deterministic_findings: Sequence[str] = (),
) -> List[BaseMessage]:
    """Build the judge context with only plan/result/finding material."""

    validated = _validate_result(result)
    context = {
        "instruction": step.instruction,
        "success_criteria": list(step.success_criteria),
        "step_result": {
            "status": validated.status,
            "output": validated.output,
            "data": validated.data,
            "error": validated.error,
        },
        "deterministic_findings": list(deterministic_findings),
    }
    payload = _trim(
        json.dumps(context, default=str, sort_keys=True),
        MAX_REVIEW_CONTEXT_CHARS,
    )
    return [
        SystemMessage(
            content=(
                "You are a conservative reviewer. Decide only whether the "
                "recorded StepResult satisfies the assigned PlanStep and its "
                "success criteria. You cannot authorize or execute tools. "
                "Return passed=true or passed=false with actionable feedback."
            )
        ),
        HumanMessage(content=f"REVIEW CONTEXT:\n{payload}"),
    ]


def coerce_judge_decision(raw: Any) -> JudgeDecision:
    """Accept a JudgeDecision, mapping, JSON string, or message-like object."""

    if isinstance(raw, JudgeDecision):
        return raw
    if isinstance(raw, dict):
        return JudgeDecision.model_validate(raw)
    if isinstance(raw, BaseMessage):
        return coerce_judge_decision(raw.content)
    if isinstance(raw, str):
        return JudgeDecision.model_validate(json.loads(raw))
    raise TypeError(f"unsupported judge output type: {type(raw).__name__}")


def judge_result(
    step: PlanStep,
    result: Any,
    llm: Any,
    deterministic_findings: Sequence[str] = (),
) -> ReviewResult:
    """Run the optional structured judge after deterministic checks pass."""

    messages = build_judge_messages(step, result, deterministic_findings)
    try:
        decision = coerce_judge_decision(llm.invoke(messages))
    except Exception as exc:
        # The judge is optional; a judge outage does not overrule deterministic
        # safety checks, but it is surfaced in the feedback for observability.
        return ReviewResult(
            passed=True,
            feedback=f"judge_unavailable:{type(exc).__name__}: {exc}",
            deterministic=True,
        )

    if decision.passed:
        return ReviewResult(passed=True, feedback=decision.feedback)

    return ReviewResult(
        passed=False,
        feedback=decision.feedback or "LLM judge rejected the step result",
        findings=(decision.feedback or "judge_rejected",),
        retryable=True,
        deterministic=False,
    )


def review_step(
    step: PlanStep,
    result: Any,
    judge_llm: Optional[Any] = None,
) -> ReviewResult:
    """Run deterministic checks first, then the optional judge if available."""

    deterministic = deterministic_review(step, result)
    if not deterministic.passed:
        return deterministic
    if judge_llm is None:
        return deterministic
    return judge_result(
        step,
        result,
        judge_llm,
        deterministic_findings=deterministic.findings,
    )


__all__ = [
    "DEFAULT_REVIEW_MODEL",
    "JudgeDecision",
    "ReviewResult",
    "build_judge_llm",
    "build_judge_messages",
    "coerce_judge_decision",
    "deterministic_review",
    "judge_result",
    "required_data_keys",
    "review_step",
]
