"""Pure-Python plan validation. No LLM, Django or Composio calls here."""

from typing import Dict, List, Sequence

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
