"""Database-backed active agent roster.

The planner receives only ``AgentDescriptor`` objects (agent id, name,
description and the app toolkits the agent may use). Sensitive routing details
such as system prompts, tool ids and risk overrides stay in the database.
"""

from typing import Dict, List

from engine.graph.schemas import AgentDescriptor
from engine.models import Agent, AgentToolPermission, AgentToolkit


def agent_toolkit_map() -> Dict[str, List[str]]:
    """Map agent_id -> toolkit slugs the agent can actually use.

    A toolkit counts only when it is enabled, linked to the agent, and the
    agent has at least one enabled tool permission in it. That is exactly
    what tool selection will later allow, so routing and execution agree.
    """

    granted = set(
        AgentToolPermission.objects.filter(
            is_enabled=True,
            tool__is_enabled=True,
            tool__toolkit__is_enabled=True,
        ).values_list("agent_id", "tool__toolkit__slug")
    )
    linked = set(
        AgentToolkit.objects.filter(
            is_enabled=True,
            toolkit__is_enabled=True,
        ).values_list("agent_id", "toolkit__slug")
    )
    result: Dict[str, List[str]] = {}
    for agent_id, toolkit_slug in sorted(granted & linked):
        result.setdefault(agent_id, []).append(toolkit_slug)
    return result


def get_active_roster() -> List[AgentDescriptor]:
    """Return the active agent roster as planner-safe descriptors."""

    toolkits = agent_toolkit_map()
    return [
        AgentDescriptor(
            agent_id=row.agent_id,
            name=row.name,
            description=row.description,
            toolkits=toolkits.get(row.agent_id, []),
        )
        for row in Agent.objects.filter(is_active=True)
        .only("agent_id", "name", "description")
        .order_by("agent_id")
    ]
