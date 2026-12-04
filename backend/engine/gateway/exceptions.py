"""Typed gateway errors.

Keeping infrastructure failures distinct from semantic tool-correction failures
is important: only the latter consume the worker's schema-correction budget.
"""


class EngineError(Exception):
    """Base error for additive engine code."""


class GatewayError(EngineError):
    """Base error for the controlled tool gateway."""


class InvalidToolDefinitionError(GatewayError):
    """A registry entry is malformed or duplicated."""


class ToolNotAllowedError(GatewayError):
    """The requested tool is not in the agent's allowlist."""


class ToolSchemaStatusError(GatewayError):
    """The tool's schema status is not usable (deprecated or unknown)."""


class ToolArgumentError(GatewayError):
    """The model produced arguments that do not match the tool schema."""

    is_semantic = True


class ToolResponseSchemaError(GatewayError):
    """The tool reported a schema/argument error that the model may correct."""

    is_semantic = True


class ToolPermanentError(GatewayError):
    """A non-retryable tool failure."""


class ToolTimeoutError(GatewayError):
    """A timeout while contacting the tool provider."""


class ToolRateLimitError(GatewayError):
    """A transient rate-limit response (HTTP 429)."""


class ToolTransientError(GatewayError):
    """A transient provider failure, typically HTTP 5xx."""


class CircuitBreakerOpenError(GatewayError):
    """A toolkit's circuit breaker is open; the call was not attempted."""
