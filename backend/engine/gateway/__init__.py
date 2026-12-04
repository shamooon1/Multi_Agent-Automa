"""Controlled tool gateway package.

Only :mod:`engine.gateway.client` is allowed to import Composio/MCP.
"""

from engine.gateway.client import (
    ComposioToolGateway,
    ConnectedAccountInfo,
    ToolExecutionResult,
    ToolGatewayProtocol,
)
from engine.gateway.exceptions import (
    CircuitBreakerOpenError,
    GatewayError,
    InvalidToolDefinitionError,
    ToolArgumentError,
    ToolNotAllowedError,
    ToolPermanentError,
    ToolRateLimitError,
    ToolResponseSchemaError,
    ToolSchemaStatusError,
    ToolTimeoutError,
    ToolTransientError,
)
from engine.gateway.registry import (
    ACTIVE_SCHEMA_STATUS,
    DEPRECATED_SCHEMA_STATUS,
    ToolDefinition,
    ToolRegistry,
    normalize_tool_definition,
)
from engine.gateway.idempotency import (
    DjangoIdempotencyStore,
    IdempotencyInProgressError,
    IdempotencyLookup,
    IdempotentToolGateway,
    InMemoryIdempotencyStore,
    arguments_hash,
    build_idempotency_key,
    normalize_arguments,
    unconfirmed_mutations,
)
from engine.gateway.resilience import CircuitBreaker, RetryPolicy, call_with_retry

__all__ = [
    "ACTIVE_SCHEMA_STATUS",
    "CircuitBreaker",
    "CircuitBreakerOpenError",
    "ComposioToolGateway",
    "ConnectedAccountInfo",
    "DEPRECATED_SCHEMA_STATUS",
    "DjangoIdempotencyStore",
    "GatewayError",
    "IdempotencyInProgressError",
    "IdempotencyLookup",
    "IdempotentToolGateway",
    "InMemoryIdempotencyStore",
    "InvalidToolDefinitionError",
    "RetryPolicy",
    "ToolArgumentError",
    "ToolDefinition",
    "ToolExecutionResult",
    "ToolGatewayProtocol",
    "ToolNotAllowedError",
    "ToolPermanentError",
    "ToolRateLimitError",
    "ToolRegistry",
    "ToolResponseSchemaError",
    "ToolSchemaStatusError",
    "ToolTimeoutError",
    "ToolTransientError",
    "arguments_hash",
    "build_idempotency_key",
    "call_with_retry",
    "normalize_arguments",
    "normalize_tool_definition",
    "unconfirmed_mutations",
]
