"""Pure-Python plan validation. No LLM, Django or Composio calls here."""

import re
from typing import Dict, List, Sequence, Set

from engine.graph.schemas import AgentDescriptor, Budget, Plan, PlanStep


def _cycle_errors(steps: Sequence[PlanStep]) -> List[str]:
    """Return one human-readable error per detected dependency cycle."""

    order = [step.id for step in steps]
    graph: Dict[str, List[str]] = {
        step.id: [dep for dep in step.depends_on if dep in set(order)] for step in steps
    }
    state: Dict[str, int] = {}  # 0 = visiting, 1 = done
    errors: List[str] = []

    def visit(node: str, path: List[str]) -> None:
        state[node] = 0
        for dependency in graph.get(node, []):
            if state.get(dependency) == 0:
                start = path.index(dependency) if dependency in path else 0
                errors.append(
                    "cyclic_dependency:" + "->".join(path[start:] + [dependency])
                )
            elif dependency not in state:
                visit(dependency, path + [dependency])
        state[node] = 1

    for step_id in order:
        if step_id not in state:
            visit(step_id, [step_id])

    return errors


_COMPACT_RE = re.compile(r"[^a-z0-9]+")


def _compact(value: str) -> str:
    return _COMPACT_RE.sub("", (value or "").lower())


def _roster_toolkits(roster: Sequence[AgentDescriptor]) -> Dict[str, Set[str]]:
    return {agent.agent_id: set(agent.toolkits) for agent in roster}


def _normalize_slug(value: str, known: Set[str]) -> str:
    """Map "Google Sheets" / "google_sheets" to the known slug "googlesheets"."""

    if value in known:
        return value
    compact = _compact(value)
    for slug in known:
        if _compact(slug) == compact:
            return slug
    return value.strip()


def route_steps_by_toolkit(
    plan: Plan, roster: Sequence[AgentDescriptor]
) -> List[str]:
    """Move steps to an agent that has the apps they need.

    Pure and deterministic: no LLM call. Mutates ``plan`` in place and returns
    one note per rerouted step. Slugs no agent has are left untouched so the
    caller can report them as not connected.
    """

    kits = _roster_toolkits(roster)
    known: Set[str] = set().union(*kits.values()) if kits else set()
    notes: List[str] = []
    if not known:
        return notes

    for step in plan.steps:
        step.selected_toolkit_slugs = [
            _normalize_slug(slug, known)
            for slug in dict.fromkeys(step.selected_toolkit_slugs)
            if isinstance(slug, str) and slug.strip()
        ]
        needed = {slug for slug in step.selected_toolkit_slugs if slug in known}
        if not needed or needed <= kits.get(step.agent_id, set()):
            continue
        candidates = [
            agent.agent_id
            for agent in roster
            if needed <= kits.get(agent.agent_id, set())
        ]
        if not candidates:
            continue
        # Prefer the most specialised agent (fewest apps), then roster order.
        best = min(candidates, key=lambda agent_id: len(kits[agent_id]))
        notes.append(
            f"rerouted {step.id} from {step.agent_id} to {best} "
            f"(needs {', '.join(sorted(needed))})"
        )
        step.agent_id = best
    return notes


def toolkit_errors(plan: Plan, roster: Sequence[AgentDescriptor]) -> List[str]:
    """Steps whose agent lacks an app that some other agent has."""

    kits = _roster_toolkits(roster)
    known: Set[str] = set().union(*kits.values()) if kits else set()
    errors: List[str] = []
    for step in plan.steps:
        lacking = sorted(
            slug
            for slug in step.selected_toolkit_slugs
            if slug in known and slug not in kits.get(step.agent_id, set())
        )
        if lacking:
            errors.append(
                f"agent_lacks_toolkit:{step.id}:{step.agent_id}:"
                f"{','.join(lacking)} (route the step to an agent whose "
                "toolkits include it, or split it into one step per app)"
            )
    return errors


def validate_plan(
    plan: Plan,
    roster: Sequence[AgentDescriptor],
    budget: Budget | None = None,
) -> List[str]:
    """Return a list of validation errors; an empty list means the plan is safe."""

    errors: List[str] = []
    valid_agent_ids = {agent.agent_id for agent in roster}
    step_ids: set[str] = set()
    seen_step_ids: set[str] = set()

    for step in plan.steps:
        if step.id in seen_step_ids:
            errors.append(f"duplicate_step_id:{step.id}")
        seen_step_ids.add(step.id)
        step_ids.add(step.id)

        if step.agent_id not in valid_agent_ids:
            errors.append(f"unknown_agent:{step.agent_id}")

    errors.extend(toolkit_errors(plan, roster))

    for step in plan.steps:
        for dependency in step.depends_on:
            if dependency not in step_ids:
                errors.append(f"missing_dependency:{step.id}->{dependency}")
            if dependency == step.id:
                errors.append(f"self_dependency:{step.id}")

    errors.extend(_cycle_errors(plan.steps))

    if not plan.steps and not plan.needs_clarification and not plan.unsupported_parts:
        errors.append("no_steps")

    if plan.needs_clarification and not (plan.clarification_question or "").strip():
        errors.append("missing_clarification_question")

    if budget is not None and len(plan.steps) > budget.max_steps:
        errors.append(f"too_many_steps:{len(plan.steps)}>{budget.max_steps}")

    return errors
