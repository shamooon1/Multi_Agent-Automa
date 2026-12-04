"""Tool execution with Python-side allowlist and argument checks."""

from typing import Any, Dict

from engine.gateway.client import ToolExecutionResult, ToolGatewayProtocol
from engine.gateway.exceptions import ToolArgumentError
from engine.gateway.registry import ToolDefinition, ToolRegistry
from engine.worker.reason import WorkerDecision

_TYPE_CHECKS: Dict[str, Any] = {
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "object": dict,
    "array": (list, tuple),
}

SEMANTIC_ERROR_MARKERS = (
    "schema",
    "invalid argument",
    "invalid arguments",
    "validation",
    "required field",
    "missing required",
    "unexpected keyword",
    "unexpected field",
)


def is_semantic_schema_error(error: Any) -> bool:
    """Classify tool-reported errors the model may correct."""

    if not error:
        return False
    text = str(error).lower()
    return any(marker in text for marker in SEMANTIC_ERROR_MARKERS)


def _type_matches(value: Any, expected: str) -> bool:
    checker = _TYPE_CHECKS.get(expected)
    if checker is None:
        return True
    if expected in {"integer", "number"} and isinstance(value, bool):
        return False
    return isinstance(value, checker)


def validate_arguments_shape(
    decision: WorkerDecision, tool: ToolDefinition
) -> Dict[str, Any]:
    """Perform a small, dependency-free schema sanity check."""

    arguments = decision.arguments
    if not isinstance(arguments, dict):
        raise ToolArgumentError("tool arguments must be a mapping")

    schema = tool.input_schema or {}
    required = schema.get("required") or []
    if not isinstance(required, (list, tuple)):
        required = []
    missing = [name for name in required if name not in arguments]
    if missing:
        raise ToolArgumentError(
            f"missing required arguments: {', '.join(map(str, missing))}"
        )

    properties = schema.get("properties") or {}
    if not isinstance(properties, dict):
        return dict(arguments)
    mismatches = []
    for name, spec in properties.items():
        if name not in arguments or not isinstance(spec, dict):
            continue
        expected = spec.get("type")
        if isinstance(expected, str) and not _type_matches(
            arguments[name], expected
        ):
            mismatches.append(f"{name} expected {expected}")
    if mismatches:
        raise ToolArgumentError(
            "argument type mismatch: " + "; ".join(mismatches)
        )
    return dict(arguments)


def execute_decision(
    *,
    decision: WorkerDecision,
    registry: ToolRegistry,
    gateway: ToolGatewayProtocol,
    user_id: str,
    connected_account_id: Any = None,
) -> ToolExecutionResult:
    """Execute one allowlisted tool call for an explicit user."""

    if decision.action != "call_tool":
        raise ValueError("execute_decision requires a call_tool decision")

    tool = registry.get(decision.tool_id or "")
    arguments = validate_arguments_shape(decision, tool)
    return gateway.execute(
        user_id=user_id,
        tool_id=tool.tool_id,
        arguments=arguments,
        toolkit=tool.toolkit,
        connected_account_id=connected_account_id,
    )
