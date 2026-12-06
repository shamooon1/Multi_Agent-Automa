"""Authenticated internal API for the managed toolkit catalog."""

from dataclasses import asdict
from typing import Any, Dict, Optional

from django.urls import path
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from engine.api.runs import InternalEngineAuthentication
from engine.models import (
    Agent,
    AgentToolPermission,
    AgentToolkit,
    ManagedTool,
    Toolkit,
)
from engine.services.toolkit_catalog import (
    list_agent_toolkits,
    list_agent_tools,
    upsert_managed_tool,
)
from engine.services.tool_selection import (
    ToolSelectionError,
    ToolSelectionService,
)
from engine.services.toolkit_sync import ToolkitSyncService


toolkit_sync_service = ToolkitSyncService()
tool_selection_service = ToolSelectionService()


def _error(detail: str, status: int = 400) -> Response:
    return Response({"detail": detail}, status=status)


def _parse_bool(value: Any, label: str) -> Optional[bool]:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes", "on"}:
            return True
        if lowered in {"false", "0", "no", "off"}:
            return False
    raise ValueError(f"{label} must be a boolean")


def _iso(value: Any) -> Optional[str]:
    return value.isoformat() if value is not None else None


def _toolkit_payload(toolkit: Toolkit) -> Dict[str, Any]:
    payload = {
        "slug": toolkit.slug,
        "name": toolkit.name,
        "description": toolkit.description,
        "domains": list(toolkit.domains or []),
        "is_enabled": toolkit.is_enabled,
        "sync_status": toolkit.sync_status,
        "last_synced_at": _iso(toolkit.last_synced_at),
        "tool_count": toolkit.tool_count,
    }
    if hasattr(toolkit, "assignment_enabled"):
        payload["assignment_enabled"] = toolkit.assignment_enabled
    if hasattr(toolkit, "assignment_priority"):
        payload["priority"] = toolkit.assignment_priority
    if hasattr(toolkit, "enabled_tool_count"):
        payload["enabled_tool_count"] = toolkit.enabled_tool_count
    if hasattr(toolkit, "assigned_tool_count"):
        payload["assigned_tool_count"] = toolkit.assigned_tool_count
    return payload


def _tool_payload(tool: ManagedTool) -> Dict[str, Any]:
    return {
        "slug": tool.slug,
        "name": tool.name,
        "description": tool.description,
        "toolkit": tool.toolkit.slug,
        "input_schema": tool.input_schema,
        "output_schema": tool.output_schema,
        "domains": list(tool.domains or []),
        "risk_level": tool.risk_level,
        "is_enabled": tool.is_enabled,
        "is_discoverable": tool.is_discoverable,
        "is_mutating": tool.is_mutating,
        "created_at": _iso(tool.created_at),
        "updated_at": _iso(tool.updated_at),
    }


def _permission_payload(permission: AgentToolPermission) -> Dict[str, Any]:
    return {
        "is_enabled": permission.is_enabled,
        "is_default": permission.is_default,
    }


def _get_agent(agent_id: str) -> Optional[Agent]:
    try:
        return Agent.objects.get(pk=agent_id)
    except Agent.DoesNotExist:
        return None


def _get_tool_from_data(data: Dict[str, Any]) -> Optional[str]:
    value = (
        data.get("tool_slug")
        or data.get("tool")
        or data.get("slug")
    )
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()


class ToolkitListView(APIView):
    """GET /api/engine/toolkits/ with optional filters."""

    authentication_classes = [InternalEngineAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request: Any) -> Response:
        query = Toolkit.objects.all()
        agent_id = (request.query_params.get("agent_id") or "").strip()
        if agent_id:
            if not Agent.objects.filter(pk=agent_id).exists():
                return _error("agent not found", 404)
            query = query.filter(agent_links__agent_id=agent_id).distinct()

        try:
            enabled = _parse_bool(
                request.query_params.get("enabled"), "enabled"
            )
        except ValueError as exc:
            return _error(str(exc))

        if enabled is not None:
            query = query.filter(is_enabled=enabled)

        domain = (request.query_params.get("domain") or "").strip()
        toolkits = list(query.order_by("slug"))
        if domain:
            toolkits = [
                toolkit
                for toolkit in toolkits
                if domain in (toolkit.domains or [])
            ]

        return Response(
            {
                "toolkits": [_toolkit_payload(toolkit) for toolkit in toolkits],
                "count": len(toolkits),
            }
        )


class ToolkitAutoGrantView(APIView):
    """POST /api/engine/toolkits/auto-grant/ — grant safe tools for synced toolkits."""

    authentication_classes = [InternalEngineAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request: Any) -> Response:
        from engine.services.agent_registry import rebuild_registry

        # Rebuilds the single-owner registry: links, grants and clean-up.
        return Response(rebuild_registry())


class ToolkitSyncView(APIView):
    """POST /api/engine/toolkits/sync/ — refresh selected toolkits."""

    authentication_classes = [InternalEngineAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request: Any) -> Response:
        data = request.data if isinstance(request.data, dict) else {}
        toolkit_slugs = data.get("toolkit_slugs")
        if not isinstance(toolkit_slugs, list) or not toolkit_slugs:
            return _error("toolkit_slugs must be a non-empty array")

        try:
            results = toolkit_sync_service.sync_toolkits(toolkit_slugs)
        except ValueError as exc:
            return _error(str(exc))

        return Response(
            {"results": results, "count": len(results)},
            status=200,
        )


class ManagedToolListView(APIView):
    """GET /api/engine/tools/ with catalog and agent filters."""

    authentication_classes = [InternalEngineAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request: Any) -> Response:
        agent_id = (request.query_params.get("agent_id") or "").strip()
        agent = None
        if agent_id:
            agent = _get_agent(agent_id)
            if agent is None:
                return _error("agent not found", 404)
            query = list_agent_tools(agent_id, enabled_only=False)
        else:
            query = ManagedTool.objects.select_related("toolkit")

        toolkit_slug = (request.query_params.get("toolkit") or "").strip()
        if toolkit_slug:
            query = query.filter(toolkit__slug=toolkit_slug)

        try:
            enabled = _parse_bool(
                request.query_params.get("enabled"), "enabled"
            )
        except ValueError as exc:
            return _error(str(exc))
        if enabled is not None:
            query = query.filter(is_enabled=enabled)

        domain = (request.query_params.get("domain") or "").strip()
        tools = list(query.order_by("slug"))
        if domain:
            tools = [
                tool for tool in tools if domain in (tool.domains or [])
            ]

        permissions = {}
        links = {}
        if agent is not None:
            permissions = {
                permission.tool_id: permission
                for permission in AgentToolPermission.objects.filter(
                    agent=agent, tool_id__in=[tool.pk for tool in tools]
                )
            }
            links = {
                link.toolkit_id: link.is_enabled
                for link in AgentToolkit.objects.filter(agent=agent)
            }

        payloads = []
        for tool in tools:
            payload = _tool_payload(tool)
            if agent is not None:
                permission = permissions.get(tool.pk)
                payload["agent_permission"] = (
                    _permission_payload(permission) if permission else None
                )
                payload["allowed"] = bool(
                    links.get(tool.toolkit_id, False)
                    and tool.is_enabled
                    and permission is not None
                    and permission.is_enabled
                )
            payloads.append(payload)

        return Response({"tools": payloads, "count": len(payloads)})


class ManagedToolDetailView(APIView):
    """PATCH /api/engine/tools/<slug>/ — edit catalog policy fields."""

    authentication_classes = [InternalEngineAuthentication]
    permission_classes = [IsAuthenticated]

    def patch(self, request: Any, tool_slug: str) -> Response:
        tool = ManagedTool.objects.select_related("toolkit").filter(
            slug=tool_slug
        ).first()
        if tool is None:
            return _error("tool not found", 404)

        data = request.data if isinstance(request.data, dict) else {}
        updates: Dict[str, Any] = {}
        try:
            if "enabled" in data or "is_enabled" in data:
                updates["is_enabled"] = _parse_bool(
                    data.get("enabled", data.get("is_enabled")),
                    "is_enabled",
                )
            if "domains" in data:
                updates["domains"] = data.get("domains")
            if "risk_level" in data:
                updates["risk_level"] = data.get("risk_level")
        except ValueError as exc:
            return _error(str(exc))

        if not updates:
            return _error("no supported fields supplied")

        try:
            tool = upsert_managed_tool(
                slug=tool.slug,
                toolkit=tool.toolkit,
                **updates,
            )
        except ValueError as exc:
            return _error(str(exc))

        return Response({"tool": _tool_payload(tool)})


class AgentToolkitView(APIView):
    """GET/POST /api/engine/agents/<agent_id>/toolkits/."""

    authentication_classes = [InternalEngineAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request: Any, agent_id: str) -> Response:
        agent = _get_agent(agent_id)
        if agent is None:
            return _error("agent not found", 404)
        toolkits = list_agent_toolkits(agent_id)
        return Response(
            {
                "agent_id": agent.agent_id,
                "toolkits": [
                    _toolkit_payload(toolkit) for toolkit in toolkits
                ],
            }
        )

    def post(self, request: Any, agent_id: str) -> Response:
        agent = _get_agent(agent_id)
        if agent is None:
            return _error("agent not found", 404)

        data = request.data if isinstance(request.data, dict) else {}
        toolkit_slug = (
            data.get("toolkit_slug")
            or data.get("toolkit")
            or data.get("slug")
        )
        if not isinstance(toolkit_slug, str) or not toolkit_slug.strip():
            return _error("toolkit_slug is required")
        toolkit_slug = toolkit_slug.strip()

        toolkit = Toolkit.objects.filter(slug=toolkit_slug).first()
        if toolkit is None:
            return _error("toolkit not found", 404)

        try:
            if "assigned" in data:
                assigned = _parse_bool(data.get("assigned"), "assigned")
            else:
                assigned = True

            enabled = _parse_bool(
                data.get("enabled", data.get("is_enabled", True)),
                "is_enabled",
            )
            priority = data.get("priority")
            if priority is not None:
                if (
                    not isinstance(priority, int)
                    or isinstance(priority, bool)
                    or priority < 0
                ):
                    raise ValueError("priority must be a non-negative integer")
        except ValueError as exc:
            return _error(str(exc))

        if not assigned:
            link = AgentToolkit.objects.filter(
                agent=agent, toolkit=toolkit
            ).first()
            if link is not None:
                link.delete()
            return Response(
                {
                    "agent_id": agent.agent_id,
                    "toolkit": toolkit.slug,
                    "assigned": False,
                    "removed": link is not None,
                }
            )

        defaults: Dict[str, Any] = {"is_enabled": enabled}
        if priority is not None:
            defaults["priority"] = priority
        link, created = AgentToolkit.objects.update_or_create(
            agent=agent,
            toolkit=toolkit,
            defaults=defaults,
        )
        return Response(
            {
                "agent_id": agent.agent_id,
                "toolkit": toolkit.slug,
                "assigned": True,
                "is_enabled": link.is_enabled,
                "priority": link.priority,
                "created": created,
            },
            status=201 if created else 200,
        )


class AgentToolView(APIView):
    """POST /api/engine/agents/<agent_id>/tools/ — set a tool permission."""

    authentication_classes = [InternalEngineAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request: Any, agent_id: str) -> Response:
        agent = _get_agent(agent_id)
        if agent is None:
            return _error("agent not found", 404)

        data = request.data if isinstance(request.data, dict) else {}
        tool_slug = _get_tool_from_data(data)
        if tool_slug is None:
            return _error("tool_slug is required")

        tool = ManagedTool.objects.select_related("toolkit").filter(
            slug=tool_slug
        ).first()
        if tool is None:
            return _error("tool not found", 404)

        link = AgentToolkit.objects.filter(
            agent=agent, toolkit=tool.toolkit
        ).first()
        if link is None:
            return _error(
                "tool belongs to a toolkit that is not assigned to this agent"
            )

        try:
            enabled = _parse_bool(
                data.get("enabled", data.get("is_enabled", True)),
                "is_enabled",
            )
            is_default = None
            if "is_default" in data:
                is_default = _parse_bool(data.get("is_default"), "is_default")
        except ValueError as exc:
            return _error(str(exc))

        permission, created = AgentToolPermission.objects.get_or_create(
            agent=agent,
            tool=tool,
            defaults={
                "is_enabled": enabled,
                "is_default": bool(is_default),
            },
        )
        if not created:
            permission.is_enabled = enabled
            update_fields = ["is_enabled"]
            if is_default is not None:
                permission.is_default = is_default
                update_fields.append("is_default")
            permission.save(update_fields=update_fields)

        return Response(
            {
                "agent_id": agent.agent_id,
                "tool": tool.slug,
                "created": created,
                "permission": _permission_payload(permission),
                "allowed": bool(
                    link.is_enabled
                    and tool.is_enabled
                    and permission.is_enabled
                ),
            },
            status=201 if created else 200,
        )


class ToolSelectionView(APIView):
    """POST /api/engine/tool-selection/ — deterministic task tool selection."""

    authentication_classes = [InternalEngineAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request: Any) -> Response:
        data = request.data if isinstance(request.data, dict) else {}
        agent_id = data.get("agent_id")
        if not isinstance(agent_id, str) or not agent_id.strip():
            return _error("agent_id is required")
        agent_id = agent_id.strip()
        if not Agent.objects.filter(pk=agent_id, is_active=True).exists():
            return _error("agent not found or inactive", 404)

        task_text = data.get("task_text")
        if not isinstance(task_text, str) or not task_text.strip():
            return _error("task_text is required")

        try:
            selection = tool_selection_service.select_tools_for_task(
                agent_id=agent_id,
                task_text=task_text,
                requested_tool_ids=data.get("requested_tool_ids"),
                max_tools=data.get("max_tools", 12),
            )
        except ToolSelectionError as exc:
            return _error(str(exc))

        return Response(asdict(selection))


urlpatterns = [
    path("toolkits/", ToolkitListView.as_view(), name="engine-toolkits-list"),
    path(
        "toolkits/auto-grant/",
        ToolkitAutoGrantView.as_view(),
        name="engine-toolkits-auto-grant",
    ),
    path(
        "toolkits/sync/",
        ToolkitSyncView.as_view(),
        name="engine-toolkits-sync",
    ),
    path("tools/", ManagedToolListView.as_view(), name="engine-tools-list"),
    path(
        "tool-selection/",
        ToolSelectionView.as_view(),
        name="engine-tool-selection",
    ),
    path(
        "tools/<str:tool_slug>/",
        ManagedToolDetailView.as_view(),
        name="engine-tools-detail",
    ),
    path(
        "agents/<str:agent_id>/toolkits/",
        AgentToolkitView.as_view(),
        name="engine-agent-toolkits",
    ),
    path(
        "agents/<str:agent_id>/tools/",
        AgentToolView.as_view(),
        name="engine-agent-tools",
    ),
]
