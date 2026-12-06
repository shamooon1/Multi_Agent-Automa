"""Plan creation with deterministic per-step tool selection.

The planner chooses agents and produces a validated :class:`Plan`. This service
then resolves the concrete tools each step may use and embeds that selection in
the returned plan so the existing plan-run service can execute it without
re-planning.
"""

from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

from pydantic import ValidationError

from engine.graph.schemas import AgentDescriptor, PlanningResult
from engine.graph.supervisor.planner import plan_request
from engine.registry.agents import get_active_roster
from engine.services.tool_selection import (
    DEFAULT_MAX_TOOLS,
    ToolSelectionResult,
    ToolSelectionService,
)


class PlanningServiceError(ValueError):
    """Plan creation could not produce a usable planning result."""


def _dedupe(values: Iterable[str]) -> List[str]:
    result: List[str] = []
    for value in values:
        if value and value not in result:
            result.append(value)
    return result


class PlanningService:
    """Create validated plans and attach deterministic tool selections."""

    def __init__(
        self,
        *,
        planner: Callable[..., Any] = plan_request,
        roster_loader: Callable[[], Sequence[AgentDescriptor]] = get_active_roster,
        selection_service: Optional[ToolSelectionService] = None,
    ) -> None:
        self.planner = planner
        self.roster_loader = roster_loader
        self.selection_service = selection_service or ToolSelectionService()

    def create_plan(
        self,
        prompt: str,
        *,
        requested_tool_ids: Optional[Iterable[str]] = None,
        max_tools: int = DEFAULT_MAX_TOOLS,
    ) -> Dict[str, Any]:
        if not isinstance(prompt, str) or not prompt.strip():
            raise PlanningServiceError("prompt is required")

        roster = tuple(self.roster_loader())
        try:
            raw_result = self.planner(prompt, roster)
        except Exception as exc:
            return {
                "ok": False,
                "status": "failed",
                "attempts": 0,
                "errors": [
                    f"planner_error:{type(exc).__name__}",
                    f"planner_detail:{str(exc).strip()[:400]}",
                ],
                "plan": None,
                "steps": [],
                "selected_agents": [],
                "selected_tool_ids": [],
                "selected_toolkit_slugs": [],
                "unavailable_tool_ids": [],
                "missing_toolkits": [],
            }

        try:
            result = (
                raw_result
                if isinstance(raw_result, PlanningResult)
                else PlanningResult.model_validate(raw_result)
            )
        except (ValidationError, TypeError, ValueError) as exc:
            return {
                "ok": False,
                "status": "failed",
                "attempts": 0,
                "errors": [f"planner_result_invalid:{type(exc).__name__}"],
                "plan": None,
                "steps": [],
                "selected_agents": [],
                "selected_tool_ids": [],
                "selected_toolkit_slugs": [],
                "unavailable_tool_ids": [],
                "missing_toolkits": [],
            }

        errors = list(result.errors)
        notes = list(result.notes)
        known_toolkits = {
            slug for agent in roster for slug in agent.toolkits
        }
        not_connected: List[str] = []
        if result.plan is not None and result.status == "planned":
            for step in result.plan.steps:
                for slug in step.selected_toolkit_slugs:
                    if slug not in known_toolkits and slug not in not_connected:
                        not_connected.append(slug)
        if not_connected:
            # Stop before running anything: no agent can use these apps yet.
            errors.append(
                "toolkit_not_available:"
                + ",".join(not_connected)
                + " (connect and sync it on the Toolkits page, then use "
                "Sync all so an agent gets its tools)"
            )
        step_payloads: List[Dict[str, Any]] = []
        selected_tool_ids: List[str] = []
        selected_toolkit_slugs: List[str] = []
        unavailable_tool_ids: List[str] = []
        missing_toolkits: List[str] = []
        selected_agent_ids: List[str] = []

        if result.plan is not None:
            for step in result.plan.steps:
                selection: Optional[ToolSelectionResult] = None
                selection_error = None

                if result.status == "planned":
                    try:
                        if step.selected_tool_ids:
                            selection = self.selection_service.select_requested_tools(
                                step.agent_id,
                                step.selected_tool_ids,
                                max_tools=max_tools,
                            )
                        else:
                            selection = self.selection_service.select_tools_for_task(
                                step.agent_id,
                                step.instruction,
                                requested_tool_ids=requested_tool_ids,
                                max_tools=max_tools,
                                toolkit_slugs=step.selected_toolkit_slugs,
                            )
                    except Exception as exc:
                        selection_error = (
                            f"tool_selection_error:{type(exc).__name__}: {exc}"
                        )
                        errors.append(selection_error)

                planned_toolkits = list(step.selected_toolkit_slugs)
                if selection is not None:
                    step.selected_tool_ids = list(selection.selected_tool_ids)
                    step.selected_toolkit_slugs = list(
                        selection.selected_toolkit_slugs
                    )
                    selected_tool_ids.extend(selection.selected_tool_ids)
                    selected_toolkit_slugs.extend(
                        selection.selected_toolkit_slugs
                    )
                    unavailable_tool_ids.extend(
                        selection.unavailable_tool_ids
                    )
                    missing_toolkits.extend(selection.missing_toolkits)
                    if (
                        planned_toolkits
                        and not selection.selected_tool_ids
                    ):
                        errors.append(
                            f"no_tools_selected:{step.id}:{step.agent_id}:"
                            + ",".join(planned_toolkits)
                        )

                if step.agent_id not in selected_agent_ids:
                    selected_agent_ids.append(step.agent_id)

                step_payloads.append(
                    {
                        "id": step.id,
                        "agent_id": step.agent_id,
                        "instruction": step.instruction,
                        "depends_on": list(step.depends_on),
                        "success_criteria": list(step.success_criteria),
                        "required_data_keys": list(step.required_data_keys),
                        "selected_tool_ids": list(step.selected_tool_ids),
                        "selected_toolkit_slugs": list(
                            step.selected_toolkit_slugs
                        ),
                        "unavailable_tool_ids": (
                            list(selection.unavailable_tool_ids)
                            if selection
                            else []
                        ),
                        "missing_toolkits": (
                            list(selection.missing_toolkits) if selection else []
                        ),
                        "selection_reason": (
                            selection.selection_reason
                            if selection
                            else selection_error or "selection_not_run"
                        ),
                        "selection_error": selection_error,
                    }
                )

        roster_by_id = {agent.agent_id: agent for agent in roster}
        selected_agents = [
            {
                "agent_id": agent_id,
                "name": (
                    roster_by_id[agent_id].name
                    if agent_id in roster_by_id
                    else agent_id
                ),
            }
            for agent_id in selected_agent_ids
        ]

        return {
            "ok": bool(result.ok and not errors),
            "status": result.status,
            "attempts": result.attempts,
            "errors": errors,
            "plan": (
                result.plan.model_dump(mode="json")
                if result.plan is not None
                else None
            ),
            "steps": step_payloads,
            "selected_agents": selected_agents,
            "selected_tool_ids": _dedupe(selected_tool_ids),
            "selected_toolkit_slugs": _dedupe(selected_toolkit_slugs),
            "unavailable_tool_ids": _dedupe(unavailable_tool_ids),
            "missing_toolkits": _dedupe(missing_toolkits + not_connected),
            "notes": notes,
        }


def create_plan(
    prompt: str,
    *,
    requested_tool_ids: Optional[Iterable[str]] = None,
    max_tools: int = DEFAULT_MAX_TOOLS,
) -> Dict[str, Any]:
    """Convenience wrapper around :class:`PlanningService`."""
    return PlanningService().create_plan(
        prompt,
        requested_tool_ids=requested_tool_ids,
        max_tools=max_tools,
    )
