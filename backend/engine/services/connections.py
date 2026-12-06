"""Per-user Composio connection status.

This service never persists or returns credentials. It only reports whether an
active connected account exists for the authenticated Automa user and which
enabled tools are present in the local catalog.
"""

from dataclasses import dataclass, field, replace
from typing import List, Optional, Protocol, Sequence

from django.db.models import Count, Q

from engine.gateway.client import (
    ComposioToolGateway,
    ConnectedAccountInfo,
)
from engine.models import Toolkit


class ConnectionGatewayProtocol(Protocol):
    def list_connected_accounts(
        self, user_id: str, toolkit_slugs: Optional[Sequence[str]] = None
    ) -> List[ConnectedAccountInfo]: ...


@dataclass(frozen=True)
class ConnectionStatus:
    toolkit_slug: str
    connected: bool
    available: bool
    connected_account_ids: List[str] = field(default_factory=list)
    enabled_tool_count: int = 0
    error: Optional[str] = None
    message: str = ""


def _normalize_slugs(
    toolkit_slugs: Optional[Sequence[str]],
) -> Optional[List[str]]:
    if toolkit_slugs is None:
        return None
    if isinstance(toolkit_slugs, str):
        values = [toolkit_slugs]
    else:
        try:
            values = list(toolkit_slugs)
        except TypeError as exc:
            raise ValueError("toolkit_slugs must be a list of strings") from exc

    slugs: List[str] = []
    for value in values:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("toolkit_slugs must be a list of non-empty strings")
        slug = value.strip()
        if slug not in slugs:
            slugs.append(slug)
    return slugs


def _unavailable(
    slug: str,
    *,
    enabled_tool_count: int = 0,
    error: str,
    message: str,
) -> ConnectionStatus:
    return ConnectionStatus(
        toolkit_slug=slug,
        connected=False,
        available=False,
        connected_account_ids=[],
        enabled_tool_count=enabled_tool_count,
        error=error,
        message=message,
    )


def _account_value(account: object, key: str, default=None):
    if isinstance(account, dict):
        return account.get(key, default)
    return getattr(account, key, default)


def _apply_connection_state(
    status: ConnectionStatus,
    accounts: Sequence[object],
) -> ConnectionStatus:
    relevant = [
        account
        for account in accounts
        if str(_account_value(account, "toolkit_slug", "") or "") == status.toolkit_slug
    ]
    if not relevant:
        return replace(
            status,
            connected=False,
            available=True,
            connected_account_ids=[],
            error=None,
            message="No Composio connection for this user.",
        )

    active_ids = sorted(
        {
            str(_account_value(account, "id"))
            for account in relevant
            if str(_account_value(account, "status", "") or "").upper() == "ACTIVE"
            and not bool(_account_value(account, "is_disabled", False))
        }
    )
    if active_ids:
        return replace(
            status,
            connected=True,
            available=True,
            connected_account_ids=active_ids,
            error=None,
            message="Connected.",
        )

    statuses = sorted(
        {
            str(_account_value(account, "status", "UNKNOWN") or "UNKNOWN").upper()
            for account in relevant
        }
    )
    return replace(
        status,
        connected=False,
        available=True,
        connected_account_ids=[],
        error=None,
        message=(
            "No active Composio connection"
            + (f" (status: {', '.join(statuses)})" if statuses else "")
            + "."
        ),
    )


def get_connection_status(
    user_id: str,
    toolkit_slugs: Optional[Sequence[str]] = None,
    *,
    gateway: Optional[ConnectionGatewayProtocol] = None,
) -> List[ConnectionStatus]:
    """Return connection status for one authenticated user's toolkits.

    With no ``toolkit_slugs`` the result covers every enabled Toolkit in the
    local catalog. Requested unknown or disabled toolkits are reported as
    unavailable rather than omitted.
    """

    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("user_id is required")
    user = user_id.strip()

    requested = _normalize_slugs(toolkit_slugs)
    if requested is not None and not requested:
        return []

    toolkits = Toolkit.objects.annotate(
        enabled_tool_count=Count(
            "tools",
            filter=Q(tools__is_enabled=True),
        )
    )
    if requested is None:
        rows = {
            toolkit.slug: toolkit
            for toolkit in toolkits.filter(is_enabled=True).order_by("slug")
        }
        order = list(rows)
    else:
        rows = {
            toolkit.slug: toolkit
            for toolkit in toolkits.filter(slug__in=requested)
        }
        order = requested

    statuses = {}
    valid_slugs: List[str] = []
    for slug in order:
        toolkit = rows.get(slug)
        if toolkit is None:
            statuses[slug] = _unavailable(
                slug,
                error="toolkit_not_found",
                message=f"Toolkit '{slug}' is not managed.",
            )
        elif not toolkit.is_enabled:
            statuses[slug] = _unavailable(
                slug,
                enabled_tool_count=toolkit.enabled_tool_count,
                error="toolkit_disabled",
                message=f"Toolkit '{slug}' is disabled.",
            )
        else:
            statuses[slug] = ConnectionStatus(
                toolkit_slug=slug,
                connected=False,
                available=True,
                connected_account_ids=[],
                enabled_tool_count=toolkit.enabled_tool_count,
                error=None,
                message="Connection status not checked yet.",
            )
            valid_slugs.append(slug)

    if not valid_slugs:
        return [statuses[slug] for slug in order]

    provider = gateway or ComposioToolGateway()
    try:
        accounts = provider.list_connected_accounts(
            user_id=user,
            toolkit_slugs=valid_slugs,
        )
    except Exception:
        # Never expose provider exception text: it may contain request detail
        # or credentials. The caller gets a stable, safe error code instead.
        for slug in valid_slugs:
            statuses[slug] = _unavailable(
                slug,
                enabled_tool_count=statuses[slug].enabled_tool_count,
                error="connection_lookup_failed",
                message="Composio connection status could not be retrieved.",
            )
        return [statuses[slug] for slug in order]

    scoped_accounts = [
        account
        for account in accounts or []
        if not str(_account_value(account, "user_id", "") or "")
        or str(_account_value(account, "user_id", "")) == user
    ]
    for slug in valid_slugs:
        statuses[slug] = _apply_connection_state(
            statuses[slug],
            scoped_accounts,
        )

    return [statuses[slug] for slug in order]


# --- Hosted connect flow (in-app OAuth via Composio) -----------------------

import os
from urllib.parse import quote, urlparse

from engine.gateway.client import ConnectionNotNeeded
from engine.gateway.exceptions import GatewayError


class ConnectionFlowError(ValueError):
    """A connect/disconnect request that cannot be started."""


def app_base_url() -> str:
    raw = (
        os.getenv("APP_BASE_URL")
        or os.getenv("NEXTAUTH_URL")
        or "http://localhost:3000"
    ).strip().rstrip("/")
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ConnectionFlowError("APP_BASE_URL/NEXTAUTH_URL must be an http(s) URL")
    return raw


def _require_toolkit(toolkit_slug: object) -> str:
    if not isinstance(toolkit_slug, str) or not toolkit_slug.strip():
        raise ConnectionFlowError("toolkit_slug is required")
    slug = toolkit_slug.strip().lower()
    if not Toolkit.objects.filter(slug=slug).exists():
        raise ConnectionFlowError(f"unknown toolkit: {slug}")
    return slug


def start_connection(user_id: str, toolkit_slug: object, gateway=None) -> dict:
    """Return a Composio-hosted sign-in URL that comes back to the dashboard."""

    slug = _require_toolkit(toolkit_slug)
    callback_url = f"{app_base_url()}/dashboard/toolkits?connected={quote(slug)}"
    gateway = gateway or ComposioToolGateway()
    try:
        result = gateway.initiate_connection(user_id, slug, callback_url)
    except ConnectionNotNeeded:
        return {
            "toolkit_slug": slug,
            "redirect_url": None,
            "connection_request_id": "",
            "status": "no_auth",
        }
    except GatewayError as exc:
        raise ConnectionFlowError(
            f"Composio could not start the {slug} connection: {exc}"
        ) from exc
    if not result.get("redirect_url"):
        raise ConnectionFlowError(
            f"{slug} does not use a sign-in page; configure it in Composio."
        )
    return {"toolkit_slug": slug, **result}


def disconnect(user_id: str, toolkit_slug: object, gateway=None) -> dict:
    """Remove this user's connected accounts for one toolkit."""

    slug = _require_toolkit(toolkit_slug)
    gateway = gateway or ComposioToolGateway()
    try:
        accounts = gateway.list_connected_accounts(user_id, [slug])
        removed = []
        for account in accounts:
            if account.toolkit_slug == slug:
                gateway.delete_connected_account(user_id, account.id)
                removed.append(account.id)
    except GatewayError as exc:
        raise ConnectionFlowError(f"Composio could not disconnect {slug}: {exc}") from exc
    return {"toolkit_slug": slug, "removed": len(removed)}
