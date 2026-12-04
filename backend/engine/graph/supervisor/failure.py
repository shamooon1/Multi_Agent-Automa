"""Graceful, structured plan-failure construction."""

from dataclasses import dataclass
from typing import Literal, Mapping

from engine.graph.schemas import Plan, StepResult
from engine.graph.supervisor.aggregator import Aggregation, aggregate_results


@dataclass(frozen=True)
class FailureResult:
    """A final plan-level failure that never hides prior successes."""

    reason: str
    final_answer: str
    aggregation: Aggregation
    status: Literal["failed"] = "failed"


def build_failure_result(
    plan: Plan, results: Mapping[str, StepResult], reason: str
) -> FailureResult:
    """Build a final failure answer without raising on partial results."""

    clean_reason = str(reason or "unknown failure")
    try:
        aggregation = aggregate_results(plan, results)
        body = aggregation.final_answer
    except Exception as exc:  # defensive: failure reporting must not throw
        aggregation = Aggregation(
            final_answer="No validated step results could be rendered.",
            completed=(),
            failed=(),
            rejected=(),
            skipped=(),
            not_run=tuple(step.id for step in plan.steps),
        )
        body = f"{aggregation.final_answer} Aggregation error: {type(exc).__name__}."

    return FailureResult(
        reason=clean_reason,
        final_answer=f"Plan failed: {clean_reason}\n\n{body}",
        aggregation=aggregation,
    )
