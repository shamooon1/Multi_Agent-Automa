"""Provider-neutral toolkit synchronization.

The default provider reads Composio metadata lazily. Tests and callers can
inject any object with a ``fetch_toolkit(slug)`` method, or pass metadata
directly, so synchronization never requires live Composio access in tests.
"""

import os
from typing import Any, Dict, Iterable, List, Mapping, Optional

from django.db import transaction
from django.utils import timezone

from engine.models import Toolkit
from engine.services.toolkit_catalog import (
    refresh_tool_count,
    upsert_managed_tool,
    upsert_toolkit,
)


class ToolkitSyncError(RuntimeError):
    """Raised when a sync provider cannot return usable toolkit metadata."""


def _read(source: Any, *names: str, default: Any = None) -> Any:
    if source is None:
        return default
    if isinstance(source, Mapping):
        for name in names:
            if name in source:
                return source[name]
        return default
    for name in names:
        if hasattr(source, name):
            return getattr(source, name)
    return default


def _error_text(exc: Exception) -> str:
    message = str(exc).strip() or exc.__class__.__name__
    return f"{exc.__class__.__name__}: {message}"[:1000]


class ComposioToolkitProvider:
    """Lazy Composio provider used outside tests."""

    def __init__(self, api_key: Optional[str] = None) -> None:
        self.api_key = (
            api_key if api_key is not None else os.getenv("COMPOSIO_API_KEY", "")
        )

    def fetch_toolkit(self, slug: str) -> Dict[str, Any]:
        if not self.api_key:
            raise ToolkitSyncError("COMPOSIO_API_KEY is not configured")

        try:
            from composio import Composio
        except Exception as exc:  # pragma: no cover - dependency failure path
            raise ToolkitSyncError("Composio SDK is unavailable") from exc

        client = Composio(api_key=self.api_key)
        toolkit = client.toolkits.get(slug=slug)
        if isinstance(toolkit, list):
            toolkit = next(
                (
                    item
                    for item in toolkit
                    if _read(item, "slug", default=None) == slug
                ),
                None,
            )
        if toolkit is None:
            raise ToolkitSyncError(f"toolkit not found in Composio: {slug}")

        raw_tools = client.tools.get_raw_composio_tools(
            toolkits=[slug], limit=1000
        )
        meta = _read(toolkit, "meta", default=None)

        tools = []
        for raw in raw_tools or []:
            tool_slug = _read(raw, "slug", default=None)
            if not tool_slug:
                continue
            tools.append(
                {
                    "slug": tool_slug,
                    "name": _read(raw, "name", default=tool_slug),
                    "description": _read(
                        raw,
                        "human_description",
                        "description",
                        default="",
                    )
                    or "",
                    "input_schema": _read(
                        raw, "input_parameters", default={}
                    )
                    or {},
                    "output_schema": _read(
                        raw, "output_parameters", default={}
                    )
                    or {},
                    "is_mutating": None,
                }
            )

        return {
            "slug": _read(toolkit, "slug", default=slug),
            "name": _read(toolkit, "name", default=slug),
            "description": _read(meta, "description", default="") or "",
            "tools": tools,
        }


class ToolkitSyncService:
    """Synchronize selected toolkit and tool metadata into the database."""

    def __init__(self, provider: Optional[Any] = None) -> None:
        self.provider = provider or ComposioToolkitProvider()

    def sync_toolkit(
        self,
        slug: str,
        metadata: Optional[Any] = None,
    ) -> Dict[str, Any]:
        try:
            toolkit = upsert_toolkit(slug)
        except ValueError as exc:
            return {
                "slug": slug,
                "status": "failed",
                "error": _error_text(exc),
                "tool_count": 0,
                "synced_at": None,
            }

        try:
            payload = (
                metadata
                if metadata is not None
                else self.provider.fetch_toolkit(toolkit.slug)
            )
            if payload is None:
                raise ToolkitSyncError("sync provider returned no metadata")

            tools = _read(payload, "tools", default=[]) or []
            if not isinstance(tools, (list, tuple)):
                raise ToolkitSyncError("toolkit tools metadata must be a list")

            with transaction.atomic():
                toolkit = upsert_toolkit(
                    toolkit.slug,
                    name=_read(payload, "name", default=None),
                    description=_read(payload, "description", default=None),
                    domains=_read(payload, "domains", default=None),
                )
                for raw_tool in tools:
                    tool_slug = _read(
                        raw_tool, "slug", "tool_slug", default=None
                    )
                    if not tool_slug:
                        raise ToolkitSyncError(
                            "tool metadata is missing a slug"
                        )
                    upsert_managed_tool(
                        slug=tool_slug,
                        toolkit=toolkit,
                        name=_read(raw_tool, "name", default=None),
                        description=_read(
                            raw_tool,
                            "description",
                            "human_description",
                            default=None,
                        ),
                        input_schema=_read(
                            raw_tool,
                            "input_schema",
                            "input_parameters",
                            default=None,
                        ),
                        output_schema=_read(
                            raw_tool,
                            "output_schema",
                            "output_parameters",
                            default=None,
                        ),
                        domains=_read(raw_tool, "domains", default=None),
                        risk_level=_read(
                            raw_tool, "risk_level", default=None
                        ),
                        is_discoverable=_read(
                            raw_tool, "is_discoverable", default=None
                        ),
                        is_mutating=_read(
                            raw_tool, "is_mutating", default=None
                        ),
                    )
                    # Imported tools are never auto-enabled. Existing manual
                    # enablement is preserved because is_enabled is omitted.

                tool_count = refresh_tool_count(toolkit.pk)
                synced_at = timezone.now()
                toolkit.tool_count = tool_count
                toolkit.sync_status = Toolkit.SYNC_SYNCED
                toolkit.last_synced_at = synced_at
                toolkit.save(
                    update_fields=[
                        "tool_count",
                        "sync_status",
                        "last_synced_at",
                        "updated_at",
                    ]
                )

            return {
                "slug": toolkit.slug,
                "status": "synced",
                "tool_count": tool_count,
                "synced_at": synced_at.isoformat(),
            }
        except Exception as exc:
            toolkit.sync_status = Toolkit.SYNC_FAILED
            toolkit.save(update_fields=["sync_status", "updated_at"])
            return {
                "slug": toolkit.slug,
                "status": "failed",
                "error": _error_text(exc),
                "tool_count": toolkit.tool_count,
                "synced_at": None,
            }

    def sync_toolkits(
        self,
        toolkit_slugs: Iterable[str],
        metadata_by_slug: Optional[Mapping[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        if isinstance(toolkit_slugs, str):
            raise ValueError("toolkit_slugs must be an array")
        try:
            raw_slugs = list(toolkit_slugs)
        except TypeError as exc:
            raise ValueError("toolkit_slugs must be an array") from exc
        if not raw_slugs:
            raise ValueError("toolkit_slugs must not be empty")

        slugs: List[str] = []
        for value in raw_slugs:
            if not isinstance(value, str) or not value.strip():
                raise ValueError("each toolkit slug must be a non-empty string")
            slug = value.strip()
            if slug not in slugs:
                slugs.append(slug)

        metadata_by_slug = metadata_by_slug or {}
        results = []
        for slug in slugs:
            results.append(
                self.sync_toolkit(
                    slug,
                    metadata=metadata_by_slug.get(slug),
                )
            )
        return results


def sync_toolkit(
    slug: str,
    *,
    provider: Optional[Any] = None,
    metadata: Optional[Any] = None,
) -> Dict[str, Any]:
    """Convenience wrapper for synchronizing a single toolkit."""
    return ToolkitSyncService(provider=provider).sync_toolkit(
        slug, metadata=metadata
    )


def sync_toolkits(
    toolkit_slugs: Iterable[str],
    *,
    provider: Optional[Any] = None,
    metadata_by_slug: Optional[Mapping[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Convenience wrapper for synchronizing several toolkits."""
    return ToolkitSyncService(provider=provider).sync_toolkits(
        toolkit_slugs, metadata_by_slug=metadata_by_slug
    )
