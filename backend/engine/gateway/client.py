"""The controlled Composio gateway.

This is the ONLY new engine module that imports Composio. All callers pass
``user_id`` explicitly; no global Composio user id is read here.
"""

import os
from typing import Any, Dict, List, Optional, Protocol, Sequence

from pydantic import BaseModel, ConfigDict, Field

from engine.gateway.exceptions import (
    GatewayError,
    ToolArgumentError,
    ToolPermanentError,
    ToolRateLimitError,
    ToolTimeoutError,
    ToolTransientError,
)
from engine.gateway.registry import (
    ToolDefinition,
    normalize_tool_definition,
)
from engine.gateway.resilience import (
    CircuitBreaker,
    RetryPolicy,
    call_with_retry,
)


class ToolExecutionResult(BaseModel):
    """Sanitized-by-contract result returned by the gateway."""

    model_config = ConfigDict(extra="forbid")

    tool_id: str = Field(min_length=1)
    toolkit: str = "unknown"
    success: bool
    data: Optional[Any] = None
    error: Optional[str] = None
    is_mutating: bool = False
    idempotency_key: Optional[str] = None
    idempotency_completed: bool = False


class ConnectedAccountInfo(BaseModel):
    """Credential-free metadata about one Composio connected account."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    user_id: str = ""
    toolkit_slug: str = ""
    status: str = "UNKNOWN"
    is_disabled: bool = False


class ToolGatewayProtocol(Protocol):
    """The small surface the worker depends on."""

    def list_tools(
        self, user_id: str, tool_slugs: Optional[Sequence[str]] = None
    ) -> List[ToolDefinition]: ...

    def execute(
        self,
        user_id: str,
        tool_id: str,
        arguments: Dict[str, Any],
        *,
        toolkit: Optional[str] = None,
        connected_account_id: Optional[str] = None,
    ) -> ToolExecutionResult: ...


def _default_client_factory(**kwargs: Any) -> Any:
    """Lazy Composio construction keeps import free of API-key requirements."""

    from composio import Composio

    return Composio(**kwargs)


def _translate_exception(exc: Exception) -> GatewayError:
    """Map provider errors to typed gateway errors."""

    if isinstance(exc, GatewayError):
        return exc

    status = getattr(exc, "status_code", None)
    if status == 429:
        return ToolRateLimitError(str(exc))
    if isinstance(status, int) and 500 <= status < 600:
        return ToolTransientError(str(exc))
    if isinstance(exc, TimeoutError):
        return ToolTimeoutError(str(exc))
    if exc.__class__.__name__ in {
        "ReadTimeout",
        "ConnectTimeout",
        "WriteTimeout",
        "PoolTimeout",
    }:
        return ToolTimeoutError(str(exc))
    return ToolPermanentError(str(exc))


def _to_execution_result(
    tool_id: str,
    toolkit: str,
    response: Any,
) -> ToolExecutionResult:
    """Normalize Composio's ``ToolExecutionResponse`` mapping."""

    if isinstance(response, ToolExecutionResult):
        return response
    if not isinstance(response, dict):
        raise ToolPermanentError(
            f"unexpected tool response type: {type(response).__name__}"
        )

    successful = response.get("successful")
    if successful is None:
        successful = response.get("success", False)

    return ToolExecutionResult(
        tool_id=str(tool_id),
        toolkit=str(toolkit),
        success=bool(successful),
        data=response.get("data"),
        error=response.get("error"),
    )


def _get_value(value: Any, key: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(key, default)
    return getattr(value, key, default)


def _to_connected_account_info(item: Any) -> Optional[ConnectedAccountInfo]:
    """Keep only credential-free connection metadata."""

    account_id = _get_value(item, "id")
    if not account_id:
        return None

    toolkit = _get_value(item, "toolkit")
    if isinstance(toolkit, str):
        toolkit_slug = toolkit
    else:
        toolkit_slug = _get_value(toolkit, "slug", "") if toolkit else ""
    if not toolkit_slug:
        toolkit_slug = _get_value(item, "toolkit_slug", "")

    return ConnectedAccountInfo(
        id=str(account_id),
        user_id=str(_get_value(item, "user_id", "") or ""),
        toolkit_slug=str(toolkit_slug or ""),
        status=str(_get_value(item, "status", "UNKNOWN") or "UNKNOWN"),
        is_disabled=bool(_get_value(item, "is_disabled", False)),
    )


class ConnectionNotNeeded(ToolPermanentError):
    """The toolkit's tools run without a connected account."""


class ComposioToolGateway:
    """Composio-backed implementation of :class:`ToolGatewayProtocol`."""

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        client_factory: Optional[Any] = None,
        policy: Optional[RetryPolicy] = None,
        breaker: Optional[CircuitBreaker] = None,
    ) -> None:
        self._api_key = api_key or os.getenv("COMPOSIO_API_KEY")
        self._client_factory = client_factory or _default_client_factory
        self.policy = policy or RetryPolicy()
        self.breaker = breaker or CircuitBreaker()
        self._provider_client: Any = None
        # tool slug -> exact version reported by Composio when the tool was
        # loaded; manual execution requires a pinned version.
        self._tool_versions: Dict[str, str] = {}

    def _get_client(self) -> Any:
        if self._provider_client is None:
            kwargs: Dict[str, Any] = {
                "timeout": max(1, int(self.policy.timeout_seconds))
            }
            if self._api_key:
                kwargs["api_key"] = self._api_key
            self._provider_client = self._client_factory(**kwargs)
        return self._provider_client

    @staticmethod
    def _require_user(user_id: str) -> str:
        if user_id is None or not str(user_id).strip():
            raise ValueError("user_id is required for every gateway call")
        # Optional single-tenant mapping: when the Composio connected
        # accounts were created under a fixed Composio user/entity id (for
        # example "default" from the Composio dashboard) rather than the
        # signed-in user's email, route every engine call to that entity.
        override = os.getenv("COMPOSIO_ENGINE_ENTITY_ID", "").strip()
        if override:
            return override
        return str(user_id)

    def list_tools(
        self, user_id: str, tool_slugs: Optional[Sequence[str]] = None
    ) -> List[ToolDefinition]:
        user = self._require_user(user_id)
        slugs = list(tool_slugs) if tool_slugs else None

        def operation() -> List[Any]:
            try:
                tools_api = self._get_client().tools
                # tools.get() returns provider-wrapped tools (OpenAI function
                # format, no "slug"); the raw Composio records carry slug,
                # toolkit, schema and deprecation metadata the registry needs.
                if slugs and hasattr(tools_api, "get_raw_composio_tools"):
                    return list(tools_api.get_raw_composio_tools(tools=slugs) or [])
                return list(tools_api.get(user_id=user, tools=slugs) or [])
            except Exception as exc:
                raise _translate_exception(exc) from exc

        raw_tools = call_with_retry(
            operation,
            toolkit="tool_registry",
            policy=self.policy,
            breaker=self.breaker,
        )
        for item in raw_tools:
            slug = _get_value(item, "slug", None)
            version = _get_value(item, "version", None)
            if slug and isinstance(version, str) and version and version != "latest":
                self._tool_versions[str(slug)] = version
        return [normalize_tool_definition(item) for item in raw_tools]

    # Auth schemes where the end user supplies everything on Composio's hosted
    # connect page (an API key, token or login), so an auth config can be
    # created without developer credentials.
    USER_SUPPLIED_SCHEMES = ("API_KEY", "BEARER_TOKEN", "BASIC", "BASIC_WITH_JWT")

    def auth_plan(self, toolkit_slug: str) -> Dict[str, Any]:
        """Decide how a toolkit can be connected, from Composio's metadata.

        Returns {"kind": "existing"|"managed"|"custom"|"no_auth"|"developer_setup",
        "auth_config_id"?, "scheme"?, "modes": [...]}.
        """

        http = self._get_client().client
        configs = http.auth_configs.list(toolkit_slug=toolkit_slug)
        items = list(_get_value(configs, "items", []) or [])
        if items:
            items.sort(key=lambda item: str(_get_value(item, "created_at", "")), reverse=True)
            return {"kind": "existing", "auth_config_id": str(_get_value(items[0], "id"))}

        try:
            meta = http.toolkits.retrieve(toolkit_slug)
        except Exception:
            # Metadata unavailable: fall back to the previous behavior.
            return {"kind": "managed", "modes": []}
        managed = [str(m).upper() for m in (_get_value(meta, "composio_managed_auth_schemes", []) or [])]
        details = list(_get_value(meta, "auth_config_details", []) or [])
        modes = [str(_get_value(d, "mode", "")).upper() for d in details]
        if managed:
            return {"kind": "managed", "modes": modes}
        if not details or all(mode == "NO_AUTH" for mode in modes):
            return {"kind": "no_auth", "modes": modes}
        for detail in details:
            mode = str(_get_value(detail, "mode", "")).upper()
            fields = _get_value(detail, "fields", None)
            creation = _get_value(fields, "auth_config_creation", None)
            required = list(_get_value(creation, "required", []) or [])
            if mode in self.USER_SUPPLIED_SCHEMES and not required:
                return {"kind": "custom", "scheme": mode, "modes": modes}
        return {"kind": "developer_setup", "modes": modes}

    def _create_auth_config(self, toolkit_slug: str, auth_config: Dict[str, Any]) -> str:
        http = self._get_client().client
        try:
            created = http.auth_configs.create(
                toolkit={"slug": toolkit_slug}, auth_config=auth_config
            )
        except Exception as exc:
            text = str(exc)
            if "InsufficientPermissions" in text or "403" in text:
                raise ToolPermanentError(
                    f"{toolkit_slug} has no auth config in Composio yet, and the "
                    "COMPOSIO_API_KEY is not allowed to create one. In the Composio "
                    f"dashboard either add an auth config for {toolkit_slug} "
                    "(Auth Configs > Create), or give the API key write access to "
                    "auth_configs. Then click Connect again."
                ) from exc
            raise
        return str(_get_value(_get_value(created, "auth_config"), "id"))

    def _auth_config_id(self, toolkit_slug: str) -> str:
        """Reuse the newest auth config for a toolkit or create the right kind."""

        plan = self.auth_plan(toolkit_slug)
        kind = plan["kind"]
        if kind == "existing":
            return plan["auth_config_id"]
        if kind == "no_auth":
            raise ConnectionNotNeeded(
                f"{toolkit_slug} does not need a connection: its tools work without "
                "signing in."
            )
        if kind == "developer_setup":
            modes = ", ".join(plan.get("modes") or []) or "custom"
            raise ToolPermanentError(
                f"{toolkit_slug} has no Composio-managed sign-in ({modes}). Create an "
                "auth config for it in the Composio dashboard with your own app "
                "credentials (for OAuth: a client ID and secret from the provider), "
                "then click Connect again."
            )
        if kind == "custom":
            return self._create_auth_config(
                toolkit_slug,
                {"type": "use_custom_auth", "auth_scheme": plan["scheme"]},
            )
        return self._create_auth_config(
            toolkit_slug,
            {
                "type": "use_composio_managed_auth",
                "tool_access_config": {"tools_for_connected_account_creation": []},
            },
        )

    def initiate_connection(
        self, user_id: str, toolkit_slug: str, callback_url: str
    ) -> Dict[str, Any]:
        """Start a hosted OAuth/API-key flow for one user and toolkit.

        Returns only the redirect URL and request id; no credential is ever
        seen by Automa. Composio stores the resulting tokens.
        """

        user = self._require_user(user_id)
        try:
            auth_config_id = self._auth_config_id(toolkit_slug)
            accounts_api = self._get_client().connected_accounts
            starter = getattr(accounts_api, "link", None) or accounts_api.initiate
            request = starter(
                user_id=user,
                auth_config_id=auth_config_id,
                callback_url=callback_url,
                allow_multiple=True,
            )
        except Exception as exc:
            raise _translate_exception(exc) from exc
        return {
            "connection_request_id": str(_get_value(request, "id", "") or ""),
            "redirect_url": _get_value(request, "redirect_url", None),
            "status": str(_get_value(request, "status", "") or ""),
        }

    def delete_connected_account(self, user_id: str, account_id: str) -> None:
        """Delete one connected account after checking it belongs to the user."""

        owned = {account.id for account in self.list_connected_accounts(user_id)}
        if account_id not in owned:
            raise ToolPermanentError("connected account does not belong to this user")
        try:
            self._get_client().connected_accounts.delete(account_id)
        except Exception as exc:
            raise _translate_exception(exc) from exc

    def list_connected_accounts(
        self, user_id: str, toolkit_slugs: Optional[Sequence[str]] = None
    ) -> List[ConnectedAccountInfo]:
        """List credential-free connection metadata for exactly one user."""

        user = self._require_user(user_id)
        slugs = list(toolkit_slugs) if toolkit_slugs else None

        def operation() -> Any:
            kwargs: Dict[str, Any] = {"user_ids": [user], "limit": 100}
            if slugs:
                kwargs["toolkit_slugs"] = slugs
            try:
                return self._get_client().connected_accounts.list(**kwargs)
            except Exception as exc:
                raise _translate_exception(exc) from exc

        response = call_with_retry(
            operation,
            toolkit="connected_accounts",
            policy=self.policy,
            breaker=self.breaker,
        )
        items = (
            response
            if isinstance(response, list)
            else (_get_value(response, "items", []) or [])
        )
        accounts: List[ConnectedAccountInfo] = []
        for item in items:
            account = _to_connected_account_info(item)
            if account is not None:
                accounts.append(account)
        return accounts

    def execute(
        self,
        user_id: str,
        tool_id: str,
        arguments: Dict[str, Any],
        *,
        toolkit: Optional[str] = None,
        connected_account_id: Optional[str] = None,
    ) -> ToolExecutionResult:
        user = self._require_user(user_id)
        if not isinstance(arguments, dict):
            raise ToolArgumentError("tool arguments must be a mapping")

        def operation() -> Any:
            try:
                kwargs: Dict[str, Any] = {
                    "slug": tool_id,
                    "arguments": dict(arguments),
                    "user_id": user,
                    "connected_account_id": connected_account_id,
                }
                # Composio refuses manual execution without a toolkit version.
                # Pin the version seen at load time; otherwise use latest.
                version = self._tool_versions.get(tool_id) or os.getenv(
                    "COMPOSIO_TOOL_VERSION", ""
                ).strip()
                if version:
                    kwargs["version"] = version
                else:
                    kwargs["dangerously_skip_version_check"] = True
                return self._get_client().tools.execute(**kwargs)
            except Exception as exc:
                raise _translate_exception(exc) from exc

        response = call_with_retry(
            operation,
            toolkit=toolkit or "unknown",
            policy=self.policy,
            breaker=self.breaker,
        )
        return _to_execution_result(tool_id, toolkit or "unknown", response)
