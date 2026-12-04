"""Agent profile loading for the Universal Worker."""

from dataclasses import dataclass
from typing import Dict, Tuple

from engine.models import Agent


class AgentProfileError(Exception):
    """The requested agent cannot be used for worker execution."""


@dataclass(frozen=True)
class AgentProfile:
    """Non-sensitive runtime binding for one active agent."""

    agent_id: str
    name: str
    description: str
    system_prompt: str
    model: str
    tool_ids: Tuple[str, ...]
    risk_overrides: Dict[str, object]


def load_agent_profile(agent_id: str) -> AgentProfile:
    """Load an active agent row or fail closed."""

    if not agent_id:
        raise AgentProfileError("agent_id is required")
    try:
        row = Agent.objects.get(agent_id=agent_id, is_active=True)
    except Agent.DoesNotExist as exc:
        raise AgentProfileError(
            f"agent is unknown or inactive: {agent_id}"
        ) from exc

    return AgentProfile(
        agent_id=row.agent_id,
        name=row.name,
        description=row.description,
        system_prompt=row.system_prompt,
        model=row.model,
        tool_ids=tuple(row.tool_ids or []),
        risk_overrides=dict(row.risk_overrides or {}),
    )
