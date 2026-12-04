"""Idempotency protection for mutating tool calls.

The key is derived from ``session_id + step_id + tool_name + stable hash of
normalized, redacted arguments``. Only safe result metadata is persisted; raw
arguments and secret values are never written to the database.

Read-only tools bypass persistent keys. Every other tool is treated as
mutating, including tools whose Composio metadata does not expose mutability.
"""

import hashlib
import json
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Protocol, Sequence

from engine.gateway.client import ToolExecutionResult
from engine.gateway.registry import ToolDefinition

STATUS_IN_PROGRESS = "in_progress"
STATUS_COMPLETED = "completed"


class IdempotencyError(Exception):
    """Base class for idempotency failures."""


class IdempotencyInProgressError(IdempotencyError):
    """A matching mutation is already reserved by another execution."""


@dataclass(frozen=True)
class IdempotencyLookup:
    """Result of trying to reserve one idempotency key."""

    completed: Optional[ToolExecutionResult] = None
    acquired: bool = False
    in_progress: bool = False


class IdempotencyStoreProtocol(Protocol):
    """Persistence surface used by :class:`IdempotentToolGateway`."""

    def begin(
        self,
        key: str,
        *,
        session_id: str,
        step_id: str,
        tool_name: str,
        arguments_hash: str,
    ) -> IdempotencyLookup: ...

    def complete(self, key: str, result: ToolExecutionResult) -> None: ...

    def release(self, key: str) -> None: ...


def _redact(value: Any) -> Any:
    # Imported lazily to avoid a module-import cycle with the worker package.
    from engine.worker.finalize import redact

    return redact(value)


def _trim(value: Any, limit: int = 1200) -> str:
    text = value if isinstance(value, str) else str(value)
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def normalize_arguments(arguments: Any) -> Dict[str, Any]:
    """Return a redacted, JSON-stable mapping safe for hashing/storage."""

    if not isinstance(arguments, dict):
        raise ValueError("tool arguments must be a mapping")
    cleaned = _redact(dict(arguments))
    if not isinstance(cleaned, dict):
        return {}
    # Round-trip through JSON so ordering and scalar representations are stable.
    return json.loads(json.dumps(cleaned, default=str, sort_keys=True))


def arguments_hash(arguments: Any) -> str:
    """Stable SHA-256 over normalized, redacted arguments only."""

    canonical = json.dumps(
        normalize_arguments(arguments),
        default=str,
        separators=(",", ":"),
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_idempotency_key(
    session_id: str,
    step_id: str,
    tool_name: str,
    arguments: Any,
) -> str:
    """Build the required mutation idempotency key.

    The returned value is a 64-character SHA-256 hex digest. Raw arguments are
    not part of the persisted key material.
    """

    values = {
        "session_id": str(session_id or "").strip(),
        "step_id": str(step_id or "").strip(),
        "tool_name": str(tool_name or "").strip(),
        "arguments_hash": arguments_hash(arguments),
    }
    if not values["session_id"] or not values["step_id"] or not values["tool_name"]:
        raise ValueError("session_id, step_id and tool_name are required")
    canonical = json.dumps(values, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def safe_result_for_storage(result: ToolExecutionResult) -> ToolExecutionResult:
    """Strip secrets and bound stored result metadata."""

    data = _redact(result.data) if result.data is not None else None
    error = _trim(_redact(result.error)) if result.error is not None else None
    return result.model_copy(
        update={
            "data": data,
            "error": error,
            "is_mutating": True,
            "idempotency_completed": result.idempotency_completed,
        }
    )


class InMemoryIdempotencyStore:
    """Thread-safe, non-durable store for tests and local composition."""

    def __init__(self) -> None:
        self._completed: Dict[str, ToolExecutionResult] = {}
        self._pending: set[str] = set()
        self._lock = threading.RLock()

    def begin(
        self,
        key: str,
        *,
        session_id: str,
        step_id: str,
        tool_name: str,
        arguments_hash: str,
    ) -> IdempotencyLookup:
        with self._lock:
            existing = self._completed.get(key)
            if existing is not None:
                return IdempotencyLookup(completed=existing)
            if key in self._pending:
                return IdempotencyLookup(in_progress=True)
            self._pending.add(key)
            return IdempotencyLookup(acquired=True)

    def complete(self, key: str, result: ToolExecutionResult) -> None:
        with self._lock:
            self._completed[key] = safe_result_for_storage(
                result.model_copy(
                    update={
                        "idempotency_key": key,
                        "idempotency_completed": True,
                    }
                )
            )
            self._pending.discard(key)

    def release(self, key: str) -> None:
        with self._lock:
            self._pending.discard(key)

    def completed_count(self) -> int:
        with self._lock:
            return len(self._completed)


class DjangoIdempotencyStore:
    """Durable idempotency store backed by the ``engine_idempotencyrecord`` table."""

    def begin(
        self,
        key: str,
        *,
        session_id: str,
        step_id: str,
        tool_name: str,
        arguments_hash: str,
    ) -> IdempotencyLookup:
        from engine.models import IdempotencyRecord

        record, created = IdempotencyRecord.objects.get_or_create(
            key=key,
            defaults={
                "session_id": str(session_id),
                "step_id": str(step_id),
                "tool_name": str(tool_name),
                "arguments_hash": str(arguments_hash),
                "status": STATUS_IN_PROGRESS,
            },
        )
        if created:
            return IdempotencyLookup(acquired=True)
        if record.status == STATUS_COMPLETED:
            return IdempotencyLookup(completed=self._to_result(record))
        return IdempotencyLookup(in_progress=True)

    def complete(self, key: str, result: ToolExecutionResult) -> None:
        from engine.models import IdempotencyRecord

        safe = safe_result_for_storage(
            result.model_copy(update={"idempotency_completed": True})
        )
        IdempotencyRecord.objects.filter(key=key).update(
            status=STATUS_COMPLETED,
            toolkit=safe.toolkit,
            result_success=bool(safe.success),
            result_data=safe.data,
            result_error=safe.error or "",
            completed_at=datetime.now(timezone.utc),
        )

    def release(self, key: str) -> None:
        from engine.models import IdempotencyRecord

        IdempotencyRecord.objects.filter(
            key=key, status=STATUS_IN_PROGRESS
        ).delete()

    @staticmethod
    def _to_result(record: Any) -> ToolExecutionResult:
        return ToolExecutionResult(
            tool_id=record.tool_name,
            toolkit=record.toolkit or "unknown",
            success=bool(record.result_success),
            data=record.result_data,
            error=record.result_error or None,
            is_mutating=True,
            idempotency_key=record.key,
            idempotency_completed=True,
        )


class IdempotentToolGateway:
    """Gateway decorator that prevents duplicate successful mutations.

    The inner gateway still owns provider calls, retries, and circuit breaking.
    This decorator only adds the persistent mutation ledger.
    """

    def __init__(
        self,
        inner: Any,
        store: IdempotencyStoreProtocol,
        *,
        session_id: str,
        step_id: str,
    ) -> None:
        self.inner = inner
        self.store = store
        self.session_id = str(session_id or "")
        self.step_id = str(step_id or "")
        self._definitions: Dict[str, ToolDefinition] = {}

    def list_tools(
        self, user_id: str, tool_slugs: Optional[Sequence[str]] = None
    ) -> List[ToolDefinition]:
        tools = self.inner.list_tools(user_id=user_id, tool_slugs=tool_slugs)
        for tool in tools:
            self._definitions[tool.tool_id] = tool
        return tools

    def _is_mutating(self, tool_id: str) -> bool:
        definition = self._definitions.get(tool_id)
        # Fail safe: unknown provider tools are treated as mutating.
        return True if definition is None else bool(definition.is_mutating)

    def execute(
        self,
        user_id: str,
        tool_id: str,
        arguments: Dict[str, Any],
        *,
        toolkit: Optional[str] = None,
        connected_account_id: Optional[str] = None,
    ) -> ToolExecutionResult:
        if not self._is_mutating(tool_id):
            return self.inner.execute(
                user_id=user_id,
                tool_id=tool_id,
                arguments=arguments,
                toolkit=toolkit,
                connected_account_id=connected_account_id,
            )

        key = build_idempotency_key(
            self.session_id, self.step_id, tool_id, arguments
        )
        normalized = normalize_arguments(arguments)
        lookup = self.store.begin(
            key,
            session_id=self.session_id,
            step_id=self.step_id,
            tool_name=tool_id,
            arguments_hash=arguments_hash(normalized),
        )
        if lookup.completed is not None:
            return lookup.completed
        if lookup.in_progress:
            raise IdempotencyInProgressError(
                f"mutation already in progress for key {key}"
            )

        try:
            result = self.inner.execute(
                user_id=user_id,
                tool_id=tool_id,
                arguments=dict(arguments),
                toolkit=toolkit,
                connected_account_id=connected_account_id,
            )
        except Exception:
            self.store.release(key)
            raise

        if result.success:
            self.store.complete(key, result)
            return result.model_copy(
                update={
                    "is_mutating": True,
                    "idempotency_key": key,
                    "idempotency_completed": True,
                }
            )

        self.store.release(key)
        return result.model_copy(
            update={
                "is_mutating": True,
                "idempotency_key": key,
                "idempotency_completed": False,
            }
        )


def unconfirmed_mutations(result: Any) -> List[str]:
    """Return mutating tool IDs whose successful call lacks a completed key."""

    missing: List[str] = []
    for call in getattr(result, "tool_calls", []) or []:
        if getattr(call, "is_mutating", False) and not getattr(
            call, "idempotency_completed", False
        ):
            missing.append(getattr(call, "tool_id", "unknown"))
    return missing
