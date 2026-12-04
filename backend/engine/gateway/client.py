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
        return str(user_id)

    def list_tools(
        self, user_id: str, tool_slugs: Optional[Sequence[str]] = None
    ) -> List[ToolDefinition]:
        user = self._require_user(user_id)
        slugs = list(tool_slugs) if tool_slugs else None

        def operation() -> List[Any]:
            try:
                return list(
                    self._get_client().tools.get(user_id=user, tools=slugs) or []
                )
            except Exception as exc:
                raise _translate_exception(exc) from exc

        raw_tools = call_with_retry(
            operation,
            toolkit="tool_registry",
            policy=self.policy,
            breaker=self.breaker,
        )
        return [normalize_tool_definition(item) for item in raw_tools]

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
                return self._get_client().tools.execute(
                    slug=tool_id,
                    arguments=dict(arguments),
                    user_id=user,
                    connected_account_id=connected_account_id,
                )
            except Exception as exc:
                raise _translate_exception(exc) from exc

        response = call_with_retry(
            operation,
            toolkit=toolkit or "unknown",
            policy=self.policy,
            breaker=self.breaker,
        )
        return _to_execution_result(tool_id, toolkit or "unknown", response)
