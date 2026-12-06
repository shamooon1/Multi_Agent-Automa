"""Tool definitions and the Python-side allowlist/schema-status gate.

This module deliberately does not import Composio or MCP. The gateway client
normalizes provider-specific tool objects into :class:`ToolDefinition` before
they reach this registry.
"""

from typing import Any, Dict, Iterable, List, Mapping

from pydantic import BaseModel, ConfigDict, Field

from engine.gateway.exceptions import (
    InvalidToolDefinitionError,
    ToolNotAllowedError,
    ToolSchemaStatusError,
)

ACTIVE_SCHEMA_STATUS = "active"
DEPRECATED_SCHEMA_STATUS = "deprecated"

# Explicit, reviewed read-only tools. Composio does not expose mutability in its
# tool metadata, so unknown tools deliberately default to mutating and require
# an idempotency key. This list is data, not runtime name inference.
READ_ONLY_TOOL_IDS = frozenset(
    {
        "GITHUB_GET_A_REPOSITORY",
        "GITHUB_GET_A_USER",
        "GITHUB_GET_THE_AUTHENTICATED_USER",
        "GITHUB_LIST_COMMITS",
        "GITHUB_LIST_REPOSITORIES_FOR_A_USER",
        "GITHUB_LIST_REPOSITORIES_FOR_AN_ORGANIZATION",
        "GITHUB_LIST_REPOSITORIES_FOR_THE_AUTHENTICATED_USER",
        "GITHUB_LIST_REPOSITORY_ISSUES",
        "GITHUB_LIST_REPOSITORY_LANGUAGES",
        "GITHUB_SEARCH_REPOSITORIES",
        "GMAIL_FETCH_EMAILS",
        "GMAIL_GET_PROFILE",
        "GOOGLEDRIVE_SEARCH_FILES",
        "NOTION_QUERY_DATABASE",
        "web_search_research",
    }
)


class ToolDefinition(BaseModel):
    """Provider-neutral tool contract exposed to the Universal Worker."""

    model_config = ConfigDict(extra="forbid")

    tool_id: str = Field(min_length=1)
    toolkit: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str = ""
    input_schema: Dict[str, Any] = Field(default_factory=dict)
    schema_status: str = ACTIVE_SCHEMA_STATUS
    is_mutating: bool = True


def _attr(source: Any, name: str, default: Any = None) -> Any:
    if isinstance(source, Mapping):
        return source.get(name, default)
    return getattr(source, name, default)


def normalize_tool_definition(raw: Any) -> ToolDefinition:
    """Convert a Composio-like tool object or mapping into a ToolDefinition.

    Composio exposes deprecation via ``is_deprecated`` / ``deprecated`` rather
    than a ``schema_status`` string, so we normalize both into the contract.
    """

    # Provider-wrapped OpenAI format: {"type": "function", "function": {...}}.
    function = _attr(raw, "function", None)
    if function is not None and not _attr(raw, "slug", None):
        fn_name = _attr(function, "name", None)
        if fn_name:
            raw = {
                "slug": fn_name,
                "toolkit": str(fn_name).split("_", 1)[0].lower(),
                "name": fn_name,
                "description": _attr(function, "description", "") or "",
                "input_parameters": _attr(function, "parameters", None) or {},
            }

    tool_id = _attr(raw, "slug", None) or _attr(raw, "tool_id", None)
    if not tool_id:
        raise InvalidToolDefinitionError("tool is missing a slug/tool_id")

    toolkit_raw = _attr(raw, "toolkit", None) or "unknown"
    toolkit = _attr(toolkit_raw, "slug", None)
    if not toolkit:
        toolkit = str(toolkit_raw) if toolkit_raw else "unknown"

    deprecated = _attr(raw, "deprecated", None)
    is_deprecated = bool(
        _attr(raw, "is_deprecated", False)
        or _attr(deprecated, "is_deprecated", False)
    )
    schema_status = (
        DEPRECATED_SCHEMA_STATUS if is_deprecated else ACTIVE_SCHEMA_STATUS
    )

    name = (
        _attr(raw, "name", None)
        or _attr(raw, "display_name", None)
        or str(tool_id)
    )
    description = _attr(raw, "description", None) or _attr(
        raw, "human_description", ""
    )
    input_schema = (
        _attr(raw, "input_parameters", None)
        or _attr(raw, "input_schema", None)
        or {}
    )
    if not isinstance(input_schema, dict):
        input_schema = {}

    explicit_mutability = _attr(raw, "is_mutating", None)
    if explicit_mutability is None:
        is_mutating = str(tool_id) not in READ_ONLY_TOOL_IDS
    else:
        is_mutating = bool(explicit_mutability)

    return ToolDefinition(
        tool_id=str(tool_id),
        toolkit=str(toolkit),
        name=str(name),
        description=str(description or ""),
        input_schema=input_schema,
        schema_status=schema_status,
        is_mutating=is_mutating,
    )


class ToolRegistry:
    """An immutable allowlist of active tool definitions for one agent."""

    def __init__(self, definitions: Iterable[ToolDefinition]) -> None:
        self._by_id: Dict[str, ToolDefinition] = {}
        for definition in definitions:
            self.validate_definition(definition)
            if definition.tool_id in self._by_id:
                raise InvalidToolDefinitionError(
                    f"duplicate tool definition: {definition.tool_id}"
                )
            self._by_id[definition.tool_id] = definition

    @staticmethod
    def validate_definition(definition: ToolDefinition) -> None:
        """Reject unusable registry entries in pure Python."""

        if not isinstance(definition, ToolDefinition):
            raise InvalidToolDefinitionError(
                f"expected ToolDefinition, got {type(definition).__name__}"
            )
        if definition.schema_status != ACTIVE_SCHEMA_STATUS:
            raise ToolSchemaStatusError(
                f"tool {definition.tool_id} has unusable schema status "
                f"{definition.schema_status!r}"
            )

    def get(self, tool_id: str) -> ToolDefinition:
        """Return an allowed, active tool or fail closed."""

        definition = self._by_id.get(tool_id)
        if definition is None:
            raise ToolNotAllowedError(f"tool is not allowlisted: {tool_id}")
        self.validate_definition(definition)
        return definition

    def allowed_ids(self) -> frozenset[str]:
        return frozenset(self._by_id)

    def active_definitions(self) -> List[ToolDefinition]:
        return [self._by_id[key] for key in sorted(self._by_id)]
