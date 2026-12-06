"""Asynchronous sequential plan execution.

This service is intentionally NON-DURABLE, like the single-step run service. It
disappears on restart and will be replaced by Phase 4 checkpointing.

Plan work runs in a ThreadPoolExecutor, never in a Django request thread.
"""

import json
import math
import threading
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Literal, Optional, Sequence, Tuple

from pydantic import ValidationError

from engine.gateway.client import ToolGatewayProtocol
from engine.gateway.idempotency import (
    IdempotencyStoreProtocol,
    IdempotentToolGateway,
    InMemoryIdempotencyStore,
    unconfirmed_mutations,
)
from engine.graph.schemas import AgentDescriptor, Budget, Plan, StepResult
from engine.graph.state import merge_step_results
from engine.graph.supervisor.aggregator import Aggregation, aggregate_results
from engine.graph.supervisor.dispatcher import dispatch_next
from engine.graph.supervisor.failure import FailureResult, build_failure_result
from engine.graph.supervisor.reviewer import ReviewResult, review_step
from engine.graph.supervisor.validation import validate_plan
from engine.registry.agents import get_active_roster
from engine.services.runs import redact_step_result
from engine.worker.finalize import redact
from engine.worker.profile import AgentProfile, load_agent_profile
from engine.worker.subgraph import run_worker_step

PlanRunStatus = Literal["queued", "running", "completed", "failed"]


@dataclass
class PlanRunRecord:
    """Mutable in-process state for one sequential plan run."""

    plan_run_id: str
    session_id: str
    user_id: str
    plan: Plan
    roster: Tuple[AgentDescriptor, ...]
    budget: Budget
    status: PlanRunStatus = "queued"
    results: Dict[str, StepResult] = field(default_factory=dict)
    attempts: Dict[str, int] = field(default_factory=dict)
    review_feedback: Dict[str, str] = field(default_factory=dict)
    current_step_ids: List[str] = field(default_factory=list)
    worker_calls: int = 0
    tool_calls: int = 0
    tokens_used: int = 0
    token_usage_exact: bool = True
    budget_exceeded: Optional[str] = None
    final_answer: Optional[str] = None
    error: Optional[str] = None
    failure: Optional[FailureResult] = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class InMemoryPlanRunRegistry:
    """Thread-safe, process-local plan-run table (explicitly non-durable)."""

    def __init__(self) -> None:
        self._runs: Dict[str, PlanRunRecord] = {}
        self._lock = threading.RLock()

    def create(self, record: PlanRunRecord) -> None:
        with self._lock:
            self._runs[record.plan_run_id] = record

    def get(self, plan_run_id: str) -> Optional[PlanRunRecord]:
        with self._lock:
            return self._runs.get(plan_run_id)

    def update(self, plan_run_id: str, **changes: Any) -> None:
        with self._lock:
            record = self._runs.get(plan_run_id)
            if record is None:
                return
            for key, value in changes.items():
                setattr(record, key, value)
            record.updated_at = datetime.now(timezone.utc)

    def snapshot(self, plan_run_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            record = self._runs.get(plan_run_id)
            if record is None:
                return None
            return {
                "plan_run_id": record.plan_run_id,
                "session_id": record.session_id,
                "user_id": record.user_id,
                "status": record.status,
                "plan": record.plan.model_dump(mode="json"),
                "results": {
                    step_id: result.model_dump(mode="json")
                    for step_id, result in record.results.items()
                },
                "attempts": dict(record.attempts),
                "review_feedback": dict(record.review_feedback),
                "current_step_ids": list(record.current_step_ids),
                "worker_calls": record.worker_calls,
                "tool_calls": record.tool_calls,
                "tokens_used": record.tokens_used,
                "token_usage_exact": record.token_usage_exact,
                "budget_exceeded": record.budget_exceeded,
                "final_answer": record.final_answer,
                "error": record.error,
                "created_at": record.created_at.isoformat(),
                "updated_at": record.updated_at.isoformat(),
            }


def _default_gateway_factory() -> ToolGatewayProtocol:
    from engine.gateway.client import ComposioToolGateway

    return ComposioToolGateway()


def _default_llm_factory() -> Any:
    from engine.worker.reason import build_structured_llm

    return build_structured_llm()


BROWSER_AGENT_ID = "browser_agent"


def run_step_with_routing(**kwargs: Any) -> StepResult:
    """Send browser_agent steps to the browsing agent, the rest to the worker."""

    step = kwargs.get("step")
    if step is not None and step.agent_id == BROWSER_AGENT_ID:
        from engine.browser.runner import run_browser_step

        return run_browser_step(**kwargs)
    return run_worker_step(**kwargs)


class PlanRunService:
    """Create asynchronous sequential plan runs and expose their state."""

    def __init__(
        self,
        *,
        worker_runner: Callable[..., StepResult] = run_step_with_routing,
        gateway_factory: Callable[[], ToolGatewayProtocol] = _default_gateway_factory,
        llm_factory: Callable[[], Any] = _default_llm_factory,
        profile_loader: Callable[[str], AgentProfile] = load_agent_profile,
        roster_loader: Callable[[], Sequence[AgentDescriptor]] = get_active_roster,
        reviewer: Callable[..., ReviewResult] = review_step,
        judge_llm_factory: Optional[Callable[[], Any]] = None,
        idempotency_store: Optional[IdempotencyStoreProtocol] = None,
        max_workers: int = 2,
        executor: Optional[ThreadPoolExecutor] = None,
    ) -> None:
        self.registry = InMemoryPlanRunRegistry()
        self.worker_runner = worker_runner
        self.gateway_factory = gateway_factory
        self.llm_factory = llm_factory
        self.profile_loader = profile_loader
        self.roster_loader = roster_loader
        self.reviewer = reviewer
        self.judge_llm_factory = judge_llm_factory
        self.idempotency_store = idempotency_store or InMemoryIdempotencyStore()
        self._executor = executor or ThreadPoolExecutor(
            max_workers=max(1, max_workers), thread_name_prefix="automa-plan-run"
        )
        self._futures: Dict[str, Future] = {}

    def create_plan_run(
        self,
        *,
        session_id: str,
        user_id: str,
        plan: Any,
        roster: Optional[Sequence[AgentDescriptor]] = None,
        budget: Optional[Budget] = None,
    ) -> Dict[str, Any]:
        """Validate a Plan, enqueue sequential execution, and return at once."""

        if not session_id or not str(session_id).strip():
            raise ValueError("session_id is required")
        if not user_id or not str(user_id).strip():
            raise ValueError("user_id is required")

        try:
            validated_plan = plan if isinstance(plan, Plan) else Plan.model_validate(plan)
        except ValidationError as exc:
            raise ValueError(f"invalid Plan: {exc}") from exc

        if budget is None:
            active_budget = Budget()
        elif isinstance(budget, Budget):
            active_budget = budget
        else:
            try:
                active_budget = Budget.model_validate(budget)
            except ValidationError as exc:
                raise ValueError(f"invalid Budget: {exc}") from exc
        active_roster = tuple(roster) if roster is not None else tuple(self.roster_loader())
        # Validate structure/agents here. Step-count budget enforcement happens
        # in the execution loop so an over-budget plan can produce a graceful,
        # budget-labelled final result instead of only a 400 response.
        errors = validate_plan(validated_plan, active_roster)
        if errors:
            raise ValueError("invalid Plan: " + "; ".join(errors))

        record = PlanRunRecord(
            plan_run_id=str(uuid.uuid4()),
            session_id=str(session_id),
            user_id=str(user_id),
            plan=validated_plan,
            roster=active_roster,
            budget=active_budget,
        )
        self.registry.create(record)
        self._futures[record.plan_run_id] = self._executor.submit(
            self._execute_plan, record.plan_run_id
        )
        snapshot = self.registry.snapshot(record.plan_run_id)
        if snapshot is None:  # pragma: no cover - defensive
            raise RuntimeError("plan registry lost a freshly created run")
        return snapshot

    def get_plan_run(self, plan_run_id: str) -> Optional[Dict[str, Any]]:
        return self.registry.snapshot(plan_run_id)

    def _execute_plan(self, plan_run_id: str) -> None:
        record = self.registry.get(plan_run_id)
        if record is None:  # pragma: no cover - defensive
            return
        self.registry.update(plan_run_id, status="running")

        plan = record.plan
        state: Dict[str, Any] = {
            "session_id": record.session_id,
            "user_id": record.user_id,
            "messages": [],
            "roster": list(record.roster),
            "plan": plan,
            "results": {},
            "attempts": {},
            "review_feedback": {},
            "current_step_ids": [],
            "status": "planned",
            "final_answer": None,
            "budget": record.budget,
        }

        try:
            gateway = self.gateway_factory()
            llm = self.llm_factory()
        except Exception as exc:
            failure = build_failure_result(
                plan, state["results"], f"worker_setup:{type(exc).__name__}: {exc}"
            )
            self._finish_failure(plan_run_id, state, failure)
            return

        judge_llm = None
        if self.judge_llm_factory is not None:
            try:
                judge_llm = self.judge_llm_factory()
            except Exception:
                judge_llm = None

        try:
            while True:
                decision = dispatch_next(state)
                if decision.skipped:
                    state["results"] = merge_step_results(
                        state["results"], decision.skipped
                    )

                if decision.action == "aggregate":
                    aggregation = aggregate_results(plan, state["results"])
                    state["status"] = "done"
                    state["final_answer"] = aggregation.final_answer
                    state["current_step_ids"] = []
                    self.registry.update(
                        plan_run_id,
                        status="completed",
                        results=dict(state["results"]),
                        current_step_ids=[],
                        final_answer=aggregation.final_answer,
                        error=None,
                    )
                    return

                if decision.action == "blocked":
                    if decision.reason.startswith("plan_exceeds_budget:"):
                        detail = decision.reason.split(":", 1)[1]
                        self._finish_budget(
                            plan_run_id,
                            state,
                            f"max_steps(used={len(plan.steps)},limit={record.budget.max_steps};{detail})",
                        )
                        return
                    failure = build_failure_result(
                        plan, state["results"], decision.reason
                    )
                    self._finish_failure(plan_run_id, state, failure)
                    return

                step = decision.step
                if step is None:  # pragma: no cover - defensive
                    failure = build_failure_result(
                        plan, state["results"], "dispatcher_returned_no_step"
                    )
                    self._finish_failure(plan_run_id, state, failure)
                    return

                pre_call_budget = self._pre_call_budget_reason(record)
                if pre_call_budget:
                    self._finish_budget(plan_run_id, state, pre_call_budget)
                    return

                state["current_step_ids"] = list(decision.current_step_ids or (step.id,))
                state["attempts"][step.id] = int(
                    state["attempts"].get(step.id, 0)
                ) + 1
                record.attempts = dict(state["attempts"])
                dependency_results = {
                    dependency: state["results"][dependency]
                    for dependency in step.depends_on
                    if dependency in state["results"]
                    and state["results"][dependency].status == "success"
                }
                feedback = state["review_feedback"].get(step.id)
                step_gateway = IdempotentToolGateway(
                    gateway,
                    self.idempotency_store,
                    session_id=record.session_id,
                    step_id=step.id,
                )

                record.worker_calls += 1
                try:
                    result = self.worker_runner(
                        step=step,
                        user_id=record.user_id,
                        session_id=record.session_id,
                        gateway=step_gateway,
                        llm=llm,
                        dependency_results=dependency_results,
                        profile_loader=self.profile_loader,
                        feedback=feedback,
                    )
                    result = redact_step_result(result)
                    if result.step_id != step.id or result.agent_id != step.agent_id:
                        result = StepResult(
                            step_id=step.id,
                            agent_id=step.agent_id,
                            status="failed",
                            error="worker_result_identity_mismatch",
                        )
                except Exception as exc:
                    result = StepResult(
                        step_id=step.id,
                        agent_id=step.agent_id,
                        status="failed",
                        error=str(
                            redact(f"{type(exc).__name__}: {exc}")
                        ),
                    )

                record.tool_calls += len(result.tool_calls)
                self._record_token_usage(record, result)

                missing_mutations = unconfirmed_mutations(result)
                if result.status == "success" and missing_mutations:
                    result = StepResult(
                        step_id=step.id,
                        agent_id=step.agent_id,
                        status="failed",
                        tool_calls=result.tool_calls,
                        error=(
                            "mutation_not_confirmed:"
                            + ",".join(missing_mutations)
                        ),
                    )

                review = self._review(step, result, judge_llm)
                if not review.passed:
                    state["review_feedback"][step.id] = review.feedback
                    record.review_feedback = dict(state["review_feedback"])
                    if (
                        review.retryable
                        and int(state["attempts"].get(step.id, 0))
                        < record.budget.max_attempts_per_step
                    ):
                        state["current_step_ids"] = []
                        self.registry.update(
                            plan_run_id,
                            attempts=dict(state["attempts"]),
                            review_feedback=dict(state["review_feedback"]),
                            current_step_ids=[],
                            worker_calls=record.worker_calls,
                            tool_calls=record.tool_calls,
                            tokens_used=record.tokens_used,
                            token_usage_exact=record.token_usage_exact,
                        )
                        continue
                    result = StepResult(
                        step_id=step.id,
                        agent_id=step.agent_id,
                        status="failed",
                        tool_calls=result.tool_calls,
                        error=f"review_failed:{review.feedback}",
                        token_usage=result.token_usage,
                    )

                state["results"] = merge_step_results(
                    state["results"], {step.id: result}
                )
                state["current_step_ids"] = []
                self.registry.update(
                    plan_run_id,
                    results=dict(state["results"]),
                    attempts=dict(state["attempts"]),
                    review_feedback=dict(state["review_feedback"]),
                    current_step_ids=[],
                    worker_calls=record.worker_calls,
                    tool_calls=record.tool_calls,
                    tokens_used=record.tokens_used,
                    token_usage_exact=record.token_usage_exact,
                )

                post_step_budget = self._post_step_budget_reason(record)
                if post_step_budget:
                    self._finish_budget(plan_run_id, state, post_step_budget)
                    return
        except Exception as exc:
            failure = build_failure_result(
                plan,
                state["results"],
                f"dispatch_error:{type(exc).__name__}: {exc}",
            )
            self._finish_failure(plan_run_id, state, failure)

    def _review(self, step: Any, result: StepResult, judge_llm: Any) -> ReviewResult:
        try:
            try:
                return self.reviewer(step, result, judge_llm)
            except TypeError:
                # Allow a two-argument custom reviewer while keeping the
                # production reviewer's optional judge parameter.
                return self.reviewer(step, result)
        except Exception as exc:
            return ReviewResult(
                passed=False,
                feedback=f"reviewer_error:{type(exc).__name__}: {exc}",
                retryable=False,
            )

    @staticmethod
    def _record_token_usage(record: PlanRunRecord, result: StepResult) -> None:
        usage = result.token_usage
        if usage is not None:
            total = usage.total_tokens or (usage.input_tokens + usage.output_tokens)
            record.tokens_used += max(0, int(total))
            if usage.estimated:
                record.token_usage_exact = False
            return
        payload = result.output or ""
        payload += json.dumps(
            [call.model_dump(mode="json") for call in result.tool_calls],
            default=str,
            sort_keys=True,
        )
        payload += result.error or ""
        record.tokens_used += max(1, math.ceil(len(payload) / 4))
        record.token_usage_exact = False

    @staticmethod
    def _pre_call_budget_reason(record: PlanRunRecord) -> Optional[str]:
        budget = record.budget
        if record.worker_calls >= budget.max_worker_calls:
            return (
                f"max_worker_calls(used={record.worker_calls},"
                f"limit={budget.max_worker_calls})"
            )
        if record.tool_calls >= budget.max_tool_calls:
            return (
                f"max_tool_calls(used={record.tool_calls},"
                f"limit={budget.max_tool_calls})"
            )
        if record.tokens_used >= budget.max_tokens:
            suffix = "" if record.token_usage_exact else ";estimated=true"
            return (
                f"max_tokens(used={record.tokens_used},"
                f"limit={budget.max_tokens}{suffix})"
            )
        return None

    @staticmethod
    def _post_step_budget_reason(record: PlanRunRecord) -> Optional[str]:
        budget = record.budget
        if record.tool_calls > budget.max_tool_calls:
            return (
                f"max_tool_calls(used={record.tool_calls},"
                f"limit={budget.max_tool_calls})"
            )
        if record.tokens_used > budget.max_tokens:
            suffix = "" if record.token_usage_exact else ";estimated=true"
            return (
                f"max_tokens(used={record.tokens_used},"
                f"limit={budget.max_tokens}{suffix})"
            )
        return None

    def _finish_budget(
        self,
        plan_run_id: str,
        state: Dict[str, Any],
        exceeded: str,
    ) -> None:
        record = self.registry.get(plan_run_id)
        if record is None:  # pragma: no cover - defensive
            return
        reason = f"budget_exceeded:{exceeded}"
        record.budget_exceeded = reason
        for step in record.plan.steps:
            if step.id not in state["results"]:
                state["results"][step.id] = StepResult(
                    step_id=step.id,
                    agent_id=step.agent_id,
                    status="skipped",
                    error=reason,
                )
        failure = build_failure_result(record.plan, state["results"], reason)
        self._finish_failure(
            plan_run_id, state, failure, budget_exceeded=reason
        )

    def _finish_failure(
        self,
        plan_run_id: str,
        state: Dict[str, Any],
        failure: FailureResult,
        *,
        budget_exceeded: Optional[str] = None,
    ) -> None:
        state["status"] = "failed"
        state["final_answer"] = failure.final_answer
        state["current_step_ids"] = []
        self.registry.update(
            plan_run_id,
            status="failed",
            results=dict(state["results"]),
            attempts=dict(state["attempts"]),
            review_feedback=dict(state["review_feedback"]),
            current_step_ids=[],
            final_answer=failure.final_answer,
            error=failure.reason,
            failure=failure,
            budget_exceeded=budget_exceeded,
        )

    def shutdown(self, *, wait: bool = True) -> None:
        self._executor.shutdown(wait=wait)
