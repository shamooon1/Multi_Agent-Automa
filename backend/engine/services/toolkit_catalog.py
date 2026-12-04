"""Database-backed toolkit and managed-tool catalog services.

These services are deliberately independent of the dashboard and of live
Composio calls. Sync providers are responsible for fetching metadata; this
module only validates and persists it.
"""

import re
from typing import Any, Dict, Iterable, List, Optional, Union

from django.db.models import Count, F, Q, QuerySet

from engine.models import AgentToolkit, ManagedTool, Toolkit


TOOLKIT_SLUG_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
TOOL_SLUG_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,255}$")


def _clean_slug(value: Any, pattern: re.Pattern, label: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a string")
    slug = value.strip()
    if not slug or not pattern.match(slug):
        raise ValueError(f"invalid {label}: {value!r}")
    return slug


def _clean_name(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value.strip()


def _clean_text(value: Any, label: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a string")
    return value


def _clean_bool(value: Any, label: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{label} must be a boolean")
    return value


def _clean_domains(value: Any) -> List[str]:
    if isinstance(value, str):
        raise ValueError("domains must be a list of strings")
    try:
        values = list(value)
    except TypeError as exc:
        raise ValueError("domains must be a list of strings") from exc

    domains: List[str] = []
    for item in values:
        if not isinstance(item, str) or not item.strip():
            raise ValueError("domains must be a list of non-empty strings")
        domain = item.strip()
        if domain not in domains:
            domains.append(domain)
    return domains


def _clean_schema(value: Any, label: str) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object")
    return value


def _clean_risk_level(value: Any) -> str:
    if value not in dict(ManagedTool.RISK_LEVEL_CHOICES):
        raise ValueError(
            "risk_level must be one of: "
            + ", ".join(choice for choice, _ in ManagedTool.RISK_LEVEL_CHOICES)
        )
    return value


def _resolve_toolkit(toolkit: Union[Toolkit, int, str]) -> Toolkit:
    if isinstance(toolkit, Toolkit):
        return toolkit
    if isinstance(toolkit, int):
        return Toolkit.objects.get(pk=toolkit)
    if isinstance(toolkit, str):
        return Toolkit.objects.get(slug=toolkit)
    raise ValueError("toolkit must be a Toolkit instance, id, or slug")


def _display_name(slug: str) -> str:
    return slug.replace("_", " ").title()


def upsert_toolkit(
    slug: str,
    *,
    name: Optional[str] = None,
    description: Optional[str] = None,
    domains: Optional[Iterable[str]] = None,
    is_enabled: Optional[bool] = None,
    sync_status: Optional[str] = None,
    last_synced_at: Any = None,
    tool_count: Optional[int] = None,
) -> Toolkit:
    """Create or update one toolkit without creating duplicates."""
    clean_slug = _clean_slug(slug, TOOLKIT_SLUG_PATTERN, "toolkit slug")
    toolkit, created = Toolkit.objects.get_or_create(
        slug=clean_slug,
        defaults={"name": _display_name(clean_slug)},
    )

    if name is not None:
        toolkit.name = _clean_name(name, "toolkit name")
    if description is not None:
        toolkit.description = _clean_text(description, "toolkit description")
    if domains is not None:
        toolkit.domains = _clean_domains(domains)
    if is_enabled is not None:
        toolkit.is_enabled = _clean_bool(is_enabled, "is_enabled")
    if sync_status is not None:
        if sync_status not in dict(Toolkit.SYNC_STATUS_CHOICES):
            raise ValueError("invalid toolkit sync_status")
        toolkit.sync_status = sync_status
    if last_synced_at is not None:
        toolkit.last_synced_at = last_synced_at
    if tool_count is not None:
        if not isinstance(tool_count, int) or isinstance(tool_count, bool) or tool_count < 0:
            raise ValueError("tool_count must be a non-negative integer")
        toolkit.tool_count = tool_count

    toolkit.save()
    return toolkit


def upsert_managed_tool(
    slug: str,
    toolkit: Union[Toolkit, int, str],
    *,
    name: Optional[str] = None,
    description: Optional[str] = None,
    input_schema: Optional[Dict[str, Any]] = None,
    output_schema: Optional[Dict[str, Any]] = None,
    domains: Optional[Iterable[str]] = None,
    risk_level: Optional[str] = None,
    is_enabled: Optional[bool] = None,
    is_discoverable: Optional[bool] = None,
    is_mutating: Optional[bool] = None,
) -> ManagedTool:
    """Create or update one managed tool without auto-enabling new tools."""
    clean_slug = _clean_slug(slug, TOOL_SLUG_PATTERN, "tool slug")
    toolkit_obj = _resolve_toolkit(toolkit)

    try:
        tool = ManagedTool.objects.get(slug=clean_slug)
        created = False
    except ManagedTool.DoesNotExist:
        tool = ManagedTool(
            slug=clean_slug,
            name=name or clean_slug,
            toolkit=toolkit_obj,
            is_enabled=False,
            domains=list(toolkit_obj.domains or []),
        )
        created = True

    if created:
        if name is not None:
            tool.name = _clean_name(name, "tool name")
    elif name is not None:
        tool.name = _clean_name(name, "tool name")

    if description is not None:
        tool.description = _clean_text(description, "tool description")
    if input_schema is not None:
        tool.input_schema = _clean_schema(input_schema, "input_schema")
    if output_schema is not None:
        tool.output_schema = _clean_schema(output_schema, "output_schema")
    if domains is not None:
        tool.domains = _clean_domains(domains)
    if risk_level is not None:
        tool.risk_level = _clean_risk_level(risk_level)
    if is_enabled is not None:
        tool.is_enabled = _clean_bool(is_enabled, "is_enabled")
    if is_discoverable is not None:
        tool.is_discoverable = _clean_bool(is_discoverable, "is_discoverable")
    if is_mutating is not None:
        tool.is_mutating = _clean_bool(is_mutating, "is_mutating")

    tool.toolkit = toolkit_obj
    tool.save()
    return tool


def refresh_tool_count(toolkit_id: Union[Toolkit, int, str]) -> int:
    """Recalculate and persist a toolkit's managed-tool count."""
    toolkit = _resolve_toolkit(toolkit_id)
    count = toolkit.tools.count()
    Toolkit.objects.filter(pk=toolkit.pk).update(tool_count=count)
    toolkit.tool_count = count
    return count


def list_agent_toolkits(agent_id: str) -> QuerySet:
    """Return toolkit assignments for an agent, including disabled grants."""
    return (
        Toolkit.objects.filter(agent_links__agent_id=agent_id)
        .annotate(
            assignment_enabled=F("agent_links__is_enabled"),
            assignment_priority=F("agent_links__priority"),
            enabled_tool_count=Count(
                "tools",
                filter=Q(tools__is_enabled=True),
                distinct=True,
            ),
            assigned_tool_count=Count("tools", distinct=True),
        )
        .distinct()
        .order_by("assignment_priority", "slug")
    )


def list_agent_tools(
    agent_id: str,
    enabled_only: bool = True,
) -> QuerySet:
    """Return managed tools available through an agent's toolkit grants.

    With ``enabled_only=True`` the effective grant is applied: the toolkit
    assignment must be enabled, the tool must be globally enabled, and an
    explicit enabled per-agent permission is required. Missing permissions
    deny access by default.
    """
    links = AgentToolkit.objects.filter(agent_id=agent_id)
    if enabled_only:
        links = links.filter(is_enabled=True)

    tools = ManagedTool.objects.filter(
        toolkit_id__in=links.values("toolkit_id")
    ).select_related("toolkit")

    if enabled_only:
        tools = tools.filter(
            is_enabled=True,
            agent_permissions__agent_id=agent_id,
            agent_permissions__is_enabled=True,
        )

    return tools.distinct().order_by("slug")


def resolve_agent_allowed_tool_ids(agent_id: str) -> List[str]:
    """Return the effective, currently allowed tool slugs for an agent."""
    return list(
        list_agent_tools(agent_id, enabled_only=True).values_list(
            "slug", flat=True
        )
    )
