"""Deterministic FakeGateway used by all automated engine tests."""

from typing import Any, Dict, List, Optional, Sequence

from engine.gateway.client import ToolExecutionResult
from engine.gateway.registry import ToolDefinition


class FakeGateway:
    """In-memory gateway; never imports Composio and never uses the network."""

    def __init__(
        self,
        tools: Optional[Sequence[ToolDefinition]] = None,
        script: Optional[Sequence[Any]] = None,
        default_result: Optional[ToolExecutionResult] = None,
    ) -> None:
        self.tools: List[ToolDefinition] = list(tools or [])
        self._script: List[Any] = list(script or [])
        self.default_result = default_result
        self.calls: List[Dict[str, Any]] = []
        self.listed_users: List[str] = []

    def list_tools(
        self, user_id: str, tool_slugs: Optional[Sequence[str]] = None
    ) -> List[ToolDefinition]:
        self.listed_users.append(user_id)
        if tool_slugs is None:
            return list(self.tools)
        wanted = set(tool_slugs)
        return [tool for tool in self.tools if tool.tool_id in wanted]

    def execute(
        self,
        user_id: str,
        tool_id: str,
        arguments: Dict[str, Any],
        *,
        toolkit: Optional[str] = None,
        connected_account_id: Optional[str] = None,
    ) -> ToolExecutionResult:
        self.calls.append(
            {
                "user_id": user_id,
                "tool_id": tool_id,
                "arguments": dict(arguments),
                "toolkit": toolkit,
                "connected_account_id": connected_account_id,
            }
        )
        if self._script:
            item = self._script.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        if self.default_result is not None:
            return self.default_result.model_copy(
                update={
                    "tool_id": tool_id,
                    "toolkit": toolkit or self.default_result.toolkit,
                }
            )
        return ToolExecutionResult(
            tool_id=tool_id,
            toolkit=toolkit or "unknown",
            success=True,
            data={"ok": True},
            error=None,
        )
