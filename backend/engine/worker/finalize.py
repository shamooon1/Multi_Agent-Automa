"""Build a validated, trimmed and redacted StepResult."""

import json
import re
from typing import Any, Optional, Sequence

from engine.gateway.client import ToolExecutionResult
from engine.graph.schemas import PlanStep, StepResult, TokenUsage, ToolCallRecord
from engine.worker.reason import WorkerDecision

SECRET_KEY_RE = re.compile(
    r"(?i)(api[_-]?key|access[_-]?token|refresh[_-]?token|token|secret|"
    r"password|passwd|authorization|bearer|credential)"
)
BEARER_RE = re.compile(r"(?i)(bearer\s+)\S+")
INLINE_SECRET_RE = re.compile(
    r"(?i)(api[_-]?key|token|secret|password)([\"'\s:=]+)([^\s,;\"'}]+)"
)
MAX_TEXT_CHARS = 1200
MAX_OUTPUT_CHARS = 2000
MAX_LIST_ITEMS = 50
MAX_REDACT_DEPTH = 6


def trim(value: Any, limit: int = MAX_TEXT_CHARS) -> str:
    """Return a bounded string representation."""

    text = value if isinstance(value, str) else json.dumps(
        value, default=str, sort_keys=True
    )
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def redact(value: Any, depth: int = 0) -> Any:
    """Recursively redact secret-like keys and inline credential values."""

    if depth >= MAX_REDACT_DEPTH:
        return "[TRUNCATED]"
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            if isinstance(key, str) and SECRET_KEY_RE.search(key):
                cleaned[key] = "[REDACTED]"
            else:
                cleaned[key] = redact(item, depth + 1)
        return cleaned
    if isinstance(value, (list, tuple)):
        return [redact(item, depth + 1) for item in list(value)[:MAX_LIST_ITEMS]]
    if isinstance(value, str):
        text = BEARER_RE.sub(r"\1[REDACTED]", value)
        text = INLINE_SECRET_RE.sub(r"\1\2[REDACTED]", text)
        return trim(text)
    return value


# Provider payloads (GitHub especially) carry dozens of API-template links per
# object. They waste the model's context and bury the useful fields.
KEEP_URL_KEYS = frozenset({"html_url", "web_url", "download_url", "homepage", "web_view_link", "webviewlink"})
DROP_KEYS = frozenset({"node_id", "gravatar_id", "permissions", "license_url"})
NESTED_IDENTITY_KEYS = ("login", "name", "html_url", "email")


def compact_tool_data(value: Any, depth: int = 0) -> Any:
    """Drop API-template links and noisy metadata; keep human-useful fields."""

    if depth >= MAX_REDACT_DEPTH:
        return value
    if isinstance(value, dict):
        has_html = "html_url" in value
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            lowered = str(key).lower()
            if lowered in DROP_KEYS:
                continue
            if lowered.endswith("_url") and lowered not in KEEP_URL_KEYS:
                continue
            if lowered == "url" and has_html:
                continue
            if item is None or item == "" or item == [] or item == {}:
                continue
            if (
                depth > 0
                and isinstance(item, dict)
                and "login" in item
                and lowered in {"owner", "user", "author", "committer", "assignee", "creator"}
            ):
                item = {k: item[k] for k in NESTED_IDENTITY_KEYS if item.get(k)}
                cleaned[key] = item
                continue
            cleaned[key] = compact_tool_data(item, depth + 1)
        return cleaned
    if isinstance(value, (list, tuple)):
        return [compact_tool_data(item, depth + 1) for item in list(value)[:MAX_LIST_ITEMS]]
    return value


def serialize_result_data(result: ToolExecutionResult) -> str:
    """Render a tool payload for the step output after redaction."""

    if result.data is None:
        return ""
    cleaned = redact(compact_tool_data(result.data))
    return trim(cleaned, MAX_OUTPUT_CHARS)


def extract_result_data(result: Optional[ToolExecutionResult]) -> dict[str, Any]:
    """Expose a redacted mapping of successful tool data to dependent steps."""

    if result is None or not result.success or not isinstance(result.data, dict):
        return {}
    cleaned = redact(compact_tool_data(result.data))
    return cleaned if isinstance(cleaned, dict) else {}


def build_tool_call_record(
    decision: WorkerDecision,
    result: Optional[ToolExecutionResult] = None,
    *,
    error: Any = None,
    success: Optional[bool] = None,
) -> ToolCallRecord:
    """Create a ToolCallRecord whose payloads are safe to persist."""

    if success is None:
        success = bool(result and result.success)
    raw_error = error if error is not None else (result.error if result else None)
    cleaned_error = redact(raw_error) if raw_error is not None else None
    return ToolCallRecord(
        tool_id=decision.tool_id or "",
        arguments=redact(decision.arguments),
        result=redact(compact_tool_data(result.data)) if result is not None else None,
        error=trim(cleaned_error) if cleaned_error is not None else None,
        success=bool(success),
        is_mutating=bool(result and result.is_mutating),
        idempotency_key=result.idempotency_key if result is not None else None,
        idempotency_completed=bool(
            result and result.idempotency_completed
        ),
    )


def finalize_step(
    *,
    step: PlanStep,
    error: Any = None,
    decision: Optional[WorkerDecision] = None,
    tool_calls: Optional[Sequence[ToolCallRecord]] = None,
    last_result: Optional[ToolExecutionResult] = None,
    semantic_attempts: int = 0,
    token_usage: Optional[TokenUsage] = None,
    selected_tool_ids: Optional[Sequence[str]] = None,
    selected_toolkit_slugs: Optional[Sequence[str]] = None,
) -> StepResult:
    """Validate the final one-step outcome."""

    calls = list(tool_calls or [])
    final_error = None
    output = ""

    if error:
        status = "failed"
        final_error = trim(redact(error))
    elif decision and decision.action == "finalize":
        status = "success"
        output = trim(redact(decision.final_answer or ""))
    elif last_result and last_result.success:
        status = "success"
        output = serialize_result_data(last_result)
    else:
        status = "failed"
        final_error = "step completed without a successful tool result or answer"

    result = StepResult(
        step_id=step.id,
        agent_id=step.agent_id,
        status=status,
        output=trim(output, MAX_OUTPUT_CHARS),
        data=extract_result_data(last_result) if status == "success" else {},
        tool_calls=calls,
        error=final_error,
        token_usage=token_usage,
        selected_tool_ids=list(selected_tool_ids or []),
        selected_toolkit_slugs=list(selected_toolkit_slugs or []),
    )
    # Re-validate through the shared contract before returning.
    return StepResult.model_validate(result.model_dump())
