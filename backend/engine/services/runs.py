"""Asynchronous one-step run service.

The in-memory registry is intentionally NON-DURABLE: runs disappear on restart
and are visible only to the process that created them. Phase 4 will replace it
with LangGraph checkpointing/thread persistence.

LangGraph execution is submitted to a ThreadPoolExecutor; it never runs inside
a Django request thread.
"""

import threading
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Literal, Mapping, Optional

from pydantic import ValidationError

from engine.gateway.client import ToolGatewayProtocol
from engine.gateway.idempotency import (
    IdempotencyStoreProtocol,
    IdempotentToolGateway,
    InMemoryIdempotencyStore,
)
from engine.graph.schemas import PlanStep, StepResult
from engine.worker.finalize import redact
from engine.worker.profile import AgentProfile, load_agent_profile
from engine.worker.subgraph import run_worker_step

RunStatus = Literal["queued", "running", "completed", "failed"]


@dataclass
class RunRecord:
    """Mutable in-process state for one asynchronous step run."""

    run_id: str
    session_id: str
    user_id: str
    step: PlanStep
    status: RunStatus = "queued"
    result: Optional[StepResult] = None
    error: Optional[str] = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class InMemoryRunRegistry:
    """Thread-safe, process-local run table (explicitly non-durable)."""

    def __init__(self) -> None:
        self._runs: Dict[str, RunRecord] = {}
        self._lock = threading.RLock()

    def create(self, record: RunRecord) -> None:
        with self._lock:
            self._runs[record.run_id] = record

    def get(self, run_id: str) -> Optional[RunRecord]:
        with self._lock:
            return self._runs.get(run_id)

    def update(self, run_id: str, **changes: Any) -> None:
        with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                return
            for key, value in changes.items():
                setattr(record, key, value)
            record.updated_at = datetime.now(timezone.utc)

    def snapshot(self, run_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                return None
            return {
                "run_id": record.run_id,
                "session_id": record.session_id,
                "user_id": record.user_id,
                "status": record.status,
                "step": record.step.model_dump(mode="json"),
                "result": (
                    record.result.model_dump(mode="json")
                    if record.result is not None
                    else None
                ),
                "error": record.error,
                "created_at": record.created_at.isoformat(),
                "updated_at": record.updated_at.isoformat(),
            }


def redact_step_result(value: Any) -> StepResult:
    """Re-validate and redact any worker result before returning it."""

    if isinstance(value, StepResult):
        payload: Mapping[str, Any] = value.model_dump()
    elif isinstance(value, dict):
        payload = value
    else:
        raise TypeError(f"unexpected worker result type: {type(value).__name__}")
    # ``token_usage`` is accounting metadata, not a provider credential. The
    # generic redactor matches the word ``token`` and would otherwise replace
    # this structural field with a string, breaking the StepResult contract.
    token_usage = payload.get("token_usage")
    redacted_payload = {
        key: item for key, item in payload.items() if key != "token_usage"
    }
    cleaned = redact(redacted_payload)
    if token_usage is not None:
        cleaned["token_usage"] = token_usage
    return StepResult.model_validate(cleaned)


def _default_gateway_factory() -> ToolGatewayProtocol:
    """Lazy gateway construction; user_id is supplied per run, never global."""

    from engine.gateway.client import ComposioToolGateway

    return ComposioToolGateway()


def _default_llm_factory() -> Any:
    """Lazy Gemini construction; tests inject a deterministic fake."""

    from engine.worker.reason import build_structured_llm

    return build_structured_llm()


class RunService:
    """Create asynchronous one-step runs and expose their current state."""

    def __init__(
        self,
        *,
        worker_runner: Callable[..., StepResult] = run_worker_step,
        gateway_factory: Callable[[], ToolGatewayProtocol] = _default_gateway_factory,
        llm_factory: Callable[[], Any] = _default_llm_factory,
        profile_loader: Callable[[str], AgentProfile] = load_agent_profile,
        idempotency_store: Optional[IdempotencyStoreProtocol] = None,
        max_workers: int = 2,
        executor: Optional[ThreadPoolExecutor] = None,
    ) -> None:
        self.registry = InMemoryRunRegistry()
        self.worker_runner = worker_runner
        self.gateway_factory = gateway_factory
        self.llm_factory = llm_factory
        self.profile_loader = profile_loader
        self.idempotency_store = idempotency_store or InMemoryIdempotencyStore()
        self._executor = executor or ThreadPoolExecutor(
            max_workers=max(1, max_workers), thread_name_prefix="automa-run"
        )
        self._futures: Dict[str, Future] = {}

    def create_run(
        self,
        *,
        session_id: str,
        user_id: str,
        step: Any,
    ) -> Dict[str, Any]:
        """Validate input, enqueue the worker, and return immediately."""

        if not session_id or not str(session_id).strip():
            raise ValueError("session_id is required")
        if not user_id or not str(user_id).strip():
            raise ValueError("user_id is required")
        try:
            validated_step = (
                step if isinstance(step, PlanStep) else PlanStep.model_validate(step)
            )
        except ValidationError as exc:
            raise ValueError(f"invalid PlanStep: {exc}") from exc

        record = RunRecord(
            run_id=str(uuid.uuid4()),
            session_id=str(session_id),
            user_id=str(user_id),
            step=validated_step,
        )
        self.registry.create(record)
        self._futures[record.run_id] = self._executor.submit(
            self._execute_run, record.run_id
        )
        snapshot = self.registry.snapshot(record.run_id)
        if snapshot is None:  # pragma: no cover - defensive
            raise RuntimeError("run registry lost a freshly created run")
        return snapshot

    def get_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        return self.registry.snapshot(run_id)

    def _execute_run(self, run_id: str) -> None:
        record = self.registry.get(run_id)
        if record is None:  # pragma: no cover - defensive
            return
        self.registry.update(run_id, status="running")
        try:
            gateway = IdempotentToolGateway(
                self.gateway_factory(),
                self.idempotency_store,
                session_id=record.session_id,
                step_id=record.step.id,
            )
            result = self.worker_runner(
                step=record.step,
                user_id=record.user_id,
                session_id=record.session_id,
                gateway=gateway,
                llm=self.llm_factory(),
                profile_loader=self.profile_loader,
            )
            cleaned = redact_step_result(result)
            self.registry.update(
                run_id,
                status="completed",
                result=cleaned,
                error=None,
            )
        except Exception as exc:
            self.registry.update(
                run_id,
                status="failed",
                result=None,
                error=str(redact(f"{type(exc).__name__}: {exc}")),
            )

    def shutdown(self, *, wait: bool = True) -> None:
        """Stop the executor; used by process shutdown and tests."""

        self._executor.shutdown(wait=wait)
