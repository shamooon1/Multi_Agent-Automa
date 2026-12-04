"""Pure deterministic multi-step dispatch.

The dispatcher never calls an LLM, gateway or tool. It reads the validated
``Plan`` plus ``AgentState``-shaped mappings and returns the next action.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, Literal, Mapping, Optional, Tuple

from engine.graph.schemas import Budget, Plan, PlanStep, StepResult

DispatchAction = Literal["run_step", "aggregate", "blocked"]

TERMINAL_STATUSES = frozenset({"success", "failed", "rejected", "skipped"})
NON_PROGRESS_STATUSES = frozenset({"failed", "rejected", "skipped"})


@dataclass(frozen=True)
class DispatchDecision:
    """A deterministic next-action decision for sequential execution."""

    action: DispatchAction
    step: Optional[PlanStep] = None
    skipped: Dict[str, StepResult] = field(default_factory=dict)
    reason: str = ""
    current_step_ids: Tuple[str, ...] = ()


def _skipped_result(step: PlanStep, reason: str) -> StepResult:
    return StepResult(
        step_id=step.id,
        agent_id=step.agent_id,
        status="skipped",
        output="",
        error=reason,
    )


def _downstream_skips(
    plan: Plan, results: Mapping[str, StepResult]
) -> Dict[str, StepResult]:
    """Transitively skip steps whose dependencies did not succeed."""

    skipped: Dict[str, StepResult] = {}
    changed = True
    while changed:
        changed = False
        for step in plan.steps:
            if step.id in results or step.id in skipped:
                continue
            reasons = []
            for dependency in step.depends_on:
                dep_result = results.get(dependency)
                if dep_result is not None and dep_result.status in NON_PROGRESS_STATUSES:
                    reasons.append(f"{dependency}:{dep_result.status}")
                elif dependency in skipped:
                    reasons.append(f"{dependency}:skipped")
            if reasons:
                skipped[step.id] = _skipped_result(
                    step,
                    "dependency_not_successful:" + ", ".join(reasons),
                )
                changed = True
    return skipped


def dispatch_next(state: Mapping[str, Any]) -> DispatchDecision:
    """Select at most one ready step, aggregate, or report a blocked plan."""

    plan = state.get("plan")
    if plan is None:
        return DispatchDecision(action="blocked", reason="missing_plan")

    results: Dict[str, StepResult] = dict(state.get("results") or {})
    attempts: Dict[str, int] = dict(state.get("attempts") or {})
    current_step_ids = tuple(state.get("current_step_ids") or ())
    budget = state.get("budget") or Budget()

    steps = list(plan.steps)
    if len(steps) > budget.max_steps:
        return DispatchDecision(
            action="blocked",
            reason=f"plan_exceeds_budget:{len(steps)}>{budget.max_steps}",
        )

    for step_id in current_step_ids:
        current = results.get(step_id)
        if current is None or current.status not in TERMINAL_STATUSES:
            return DispatchDecision(
                action="blocked",
                reason=f"step_in_progress:{step_id}",
                current_step_ids=current_step_ids,
            )

    skipped = _downstream_skips(plan, results)
    effective = {**results, **skipped}

    if all(step.id in effective for step in steps):
        return DispatchDecision(
            action="aggregate",
            skipped=skipped,
            reason="all_steps_terminal",
            current_step_ids=(),
        )

    ready = []
    exhausted = []
    for step in steps:
        if step.id in effective:
            continue
        dependency_ready = all(
            dependency in results and results[dependency].status == "success"
            for dependency in step.depends_on
        )
        if not dependency_ready:
            continue
        if int(attempts.get(step.id, 0)) >= budget.max_attempts_per_step:
            exhausted.append(step.id)
        else:
            ready.append(step)

    if ready:
        step = ready[0]
        return DispatchDecision(
            action="run_step",
            step=step,
            skipped=skipped,
            reason=f"ready:{step.id}",
            current_step_ids=(step.id,),
        )

    unfinished = [step.id for step in steps if step.id not in effective]
    if exhausted:
        reason = (
            f"attempts_exhausted:{','.join(exhausted)};"
            f"unfinished:{','.join(unfinished)}"
        )
    else:
        reason = f"dependency_blocked:{','.join(unfinished)}"
    return DispatchDecision(
        action="blocked",
        skipped=skipped,
        reason=reason,
        current_step_ids=(),
    )
