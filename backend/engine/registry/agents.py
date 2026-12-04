"""Database-backed active agent roster.

The planner receives only ``AgentDescriptor`` objects (agent id, name,
description). Sensitive routing details such as system prompts, tool ids and
risk overrides stay in the database for later phases.
"""

from typing import List

from engine.graph.schemas import AgentDescriptor
from engine.models import Agent


def get_active_roster() -> List[AgentDescriptor]:
    """Return the active agent roster as planner-safe descriptors."""

    return [
        AgentDescriptor(
            agent_id=row.agent_id,
            name=row.name,
            description=row.description,
        )
        for row in Agent.objects.filter(is_active=True)
        .only("agent_id", "name", "description")
        .order_by("agent_id")
    ]
