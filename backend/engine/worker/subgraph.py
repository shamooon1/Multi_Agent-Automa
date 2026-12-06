"""One-step Universal Worker subgraph.

Flow: load_profile -> reason -> act -> (reason | finalize).

This phase does not add checkpoints, HITL gates, reviewer loops, multi-step
dispatch or streaming. It executes exactly one ``PlanStep``.
"""

from typing import (
    TYPE_CHECKING,
    Any,
    Callable,
    Dict,
    List,
    Mapping,
    Optional,
    TypedDict,
)

from langchain_core.messages import BaseMessage
from langgraph.graph import END, StateGraph

from engine.gateway.client import ToolExecutionResult, ToolGatewayProtocol
from engine.gateway.exceptions import (
    ToolArgumentError,
    ToolNotAllowedError,
    ToolResponseSchemaError,
    ToolSchemaStatusError,
)
from engine.gateway.registry import (
    ACTIVE_SCHEMA_STATUS,
    ToolDefinition,
    ToolRegistry,
)
from engine.graph.schemas import PlanStep, StepResult, ToolCallRecord
from engine.worker.act import is_semantic_schema_error, validate_arguments_shape
from engine.worker.finalize import (
    build_tool_call_record,
    finalize_step,
    trim,
)
from engine.worker.profile import AgentProfile, AgentProfileError, load_agent_profile
import json
import logging

logger = logging.getLogger(__name__)

from engine.worker.finalize import compact_tool_data

SUMMARIZE_MIN_CHARS = 600
from engine.worker.prompts import (
    build_dependency_summaries,
    build_summary_messages,
    build_worker_messages,
)
from engine.worker.reason import WorkerDecision, coerce_decision

if TYPE_CHECKING:
    from engine.services.tool_selection import ToolSelectionService

SEMANTIC_RETRY_LIMIT = 3


class WorkerState(TypedDict, total=False):
    """Ephemeral state for one worker step (not part of AgentState)."""

    session_id: str
    user_id: str
    step: PlanStep
    profile: Optional[AgentProfile]
    registry: Optional[ToolRegistry]
    allowed_tools: List[ToolDefinition]
    selected_tool_ids: List[str]
    selected_toolkit_slugs: List[str]
    selection_reason: str
    dependency_summaries: Dict[str, str]
    messages: List[BaseMessage]
    decision: Optional[WorkerDecision]
    feedback: Optional[str]
    semantic_attempts: int
    last_result: Optional[ToolExecutionResult]
    tool_calls: List[ToolCallRecord]
    error: Optional[str]
    retry: bool
    step_result: Optional[StepResult]


def initial_worker_state(
    *,
    step: PlanStep,
    user_id: str,
    session_id: str = "",
    dependency_results: Optional[Mapping[str, StepResult]] = None,
    feedback: Optional[str] = None,
) -> WorkerState:
    """Build the restricted initial state for one PlanStep."""

    return {
        "session_id": session_id,
        "user_id": str(user_id),
        "step": step,
        "profile": None,
        "registry": None,
        "allowed_tools": [],
        "selected_tool_ids": [],
        "selected_toolkit_slugs": [],
        "selection_reason": "",
        "dependency_summaries": build_dependency_summaries(dependency_results),
        "messages": [],
        "decision": None,
        "feedback": feedback,
        "semantic_attempts": 0,
        "last_result": None,
        "tool_calls": [],
        "error": None,
        "retry": False,
        "step_result": None,
    }


def _short_error(exc: BaseException) -> str:
    return trim(f"{type(exc).__name__}: {exc}", 400)


def build_worker_graph(
    *,
    gateway: ToolGatewayProtocol,
    llm: Any,
    profile_loader: Callable[[str], AgentProfile] = load_agent_profile,
    selection_service: Optional["ToolSelectionService"] = None,
    semantic_retry_limit: int = SEMANTIC_RETRY_LIMIT,
):
    """Compile a one-step worker graph with injected gateway and LLM."""

    from engine.services.tool_selection import ToolSelectionService

    selector = selection_service or ToolSelectionService()

    def load_profile_node(state: WorkerState) -> Dict[str, Any]:
        try:
            profile = profile_loader(state["step"].agent_id)
            step = state["step"]
            if step.selected_tool_ids:
                selection = selector.select_requested_tools(
                    profile.agent_id,
                    step.selected_tool_ids,
                )
            else:
                selection = selector.select_tools_for_task(
                    profile.agent_id,
                    step.instruction,
                    toolkit_slugs=step.selected_toolkit_slugs,
                )
            if selection.unavailable_tool_ids:
                return {
                    "profile": profile,
                    "registry": None,
                    "allowed_tools": [],
                    "selected_tool_ids": selection.selected_tool_ids,
                    "selected_toolkit_slugs": selection.selected_toolkit_slugs,
                    "selection_reason": selection.selection_reason,
                    "error": (
                        "tool_selection_unavailable:"
                        + ",".join(selection.unavailable_tool_ids)
                    ),
                    "retry": False,
                }

            selected_ids = set(selection.selected_tool_ids)
            tools = (
                [
                    tool
                    for tool in gateway.list_tools(
                        user_id=state["user_id"],
                        tool_slugs=selection.selected_tool_ids,
                    )
                    if tool.tool_id in selected_ids
                ]
                if selected_ids
                else []
            )
            # Composio marks some tools deprecated; skip them instead of
            # failing the whole step, as long as usable tools remain.
            usable = [
                tool for tool in tools if tool.schema_status == ACTIVE_SCHEMA_STATUS
            ]
            skipped = [tool.tool_id for tool in tools if tool not in usable]
            if skipped:
                logger.warning(
                    "skipping deprecated/unusable tools for %s: %s",
                    profile.agent_id,
                    ", ".join(skipped),
                )
            if tools and not usable:
                raise ToolSchemaStatusError(
                    "all selected tools have an unusable schema status "
                    "(deprecated): " + ", ".join(skipped)
                )
            registry = ToolRegistry(usable)
            return {
                "profile": profile,
                "registry": registry,
                "allowed_tools": registry.active_definitions(),
                "selected_tool_ids": selection.selected_tool_ids,
                "selected_toolkit_slugs": selection.selected_toolkit_slugs,
                "selection_reason": selection.selection_reason,
                "error": None,
                "retry": False,
            }
        except Exception as exc:
            return {
                "profile": None,
                "registry": None,
                "allowed_tools": [],
                "selected_tool_ids": [],
                "selected_toolkit_slugs": [],
                "selection_reason": "",
                "error": f"profile_load:{_short_error(exc)}",
                "retry": False,
            }

    def reason_node(state: WorkerState) -> Dict[str, Any]:
        attempts = int(state.get("semantic_attempts") or 0)
        if state.get("error") and not state.get("retry"):
            return {"retry": False}
        if attempts >= semantic_retry_limit:
            return {
                "error": "semantic_retry_cap",
                "retry": False,
                "feedback": None,
            }

        assert state.get("profile") is not None
        messages = build_worker_messages(
            state["step"],
            state["profile"],
            state.get("allowed_tools") or [],
            state.get("dependency_summaries") or {},
            state.get("feedback"),
        )
        try:
            decision = coerce_decision(llm.invoke(messages))
        except Exception as exc:
            attempts += 1
            if attempts >= semantic_retry_limit:
                return {
                    "semantic_attempts": attempts,
                    "error": f"semantic_decision_error:{_short_error(exc)}",
                    "retry": False,
                    "feedback": None,
                }
            return {
                "semantic_attempts": attempts,
                "feedback": f"invalid decision: {_short_error(exc)}",
                "retry": True,
                "error": None,
            }

        attempts += 1
        return {
            "messages": messages,
            "decision": decision,
            "semantic_attempts": attempts,
            "retry": False,
            "error": None,
        }

    def route_after_reason(state: WorkerState) -> str:
        if state.get("retry"):
            return "reason"
        if state.get("error") or state.get("decision") is None:
            return "finalize"
        if state["decision"].action == "call_tool":
            return "act"
        return "finalize"

    def act_node(state: WorkerState) -> Dict[str, Any]:
        decision = state.get("decision")
        if decision is None or decision.action != "call_tool":
            return {}
        calls = list(state.get("tool_calls") or [])

        try:
            registry = state["registry"]
            if registry is None:
                raise ToolNotAllowedError("tool registry is unavailable")
            tool = registry.get(decision.tool_id or "")
            arguments = validate_arguments_shape(decision, tool)
        except (ToolNotAllowedError, ToolSchemaStatusError) as exc:
            record = build_tool_call_record(
                decision, error=_short_error(exc), success=False
            )
            return {
                "tool_calls": calls + [record],
                "error": f"tool_gate:{_short_error(exc)}",
                "retry": False,
            }
        except ToolArgumentError as exc:
            record = build_tool_call_record(
                decision, error=_short_error(exc), success=False
            )
            new_calls = calls + [record]
            if int(state.get("semantic_attempts") or 0) >= semantic_retry_limit:
                return {
                    "tool_calls": new_calls,
                    "error": "semantic_retry_cap",
                    "retry": False,
                }
            return {
                "tool_calls": new_calls,
                "feedback": f"argument error: {_short_error(exc)}",
                "retry": True,
                "error": None,
            }

        try:
            result = gateway.execute(
                user_id=state["user_id"],
                tool_id=tool.tool_id,
                arguments=arguments,
                toolkit=tool.toolkit,
            )
        except Exception as exc:
            record = build_tool_call_record(
                decision, error=_short_error(exc), success=False
            )
            return {
                "tool_calls": calls + [record],
                "error": f"tool_execution:{_short_error(exc)}",
                "retry": False,
            }

        record = build_tool_call_record(decision, result)
        new_calls = calls + [record]
        if result.success:
            if result.is_mutating and not result.idempotency_completed:
                return {
                    "tool_calls": new_calls,
                    "error": "mutation_not_confirmed:idempotency_record_missing",
                    "retry": False,
                }
            return {
                "tool_calls": new_calls,
                "last_result": result,
                "retry": False,
                "error": None,
                "feedback": None,
            }

        semantic_exc: Optional[Exception] = None
        if is_semantic_schema_error(result.error):
            semantic_exc = ToolResponseSchemaError(result.error or "schema error")
        if semantic_exc is not None:
            if int(state.get("semantic_attempts") or 0) >= semantic_retry_limit:
                return {
                    "tool_calls": new_calls,
                    "error": "semantic_retry_cap",
                    "retry": False,
                }
            return {
                "tool_calls": new_calls,
                "feedback": f"tool schema error: {_short_error(semantic_exc)}",
                "retry": True,
                "error": None,
            }
        return {
            "tool_calls": new_calls,
            "error": f"tool_failed:{trim(result.error or 'unknown error')}",
            "retry": False,
        }

    def route_after_act(state: WorkerState) -> str:
        if state.get("retry"):
            return "reason"
        last = state.get("last_result")
        if not state.get("error") and last is not None and last.success:
            # Small payloads (an issue key, a message id) are already
            # readable; only spend a model call on bulky or raw data.
            try:
                size = len(json.dumps(compact_tool_data(last.data), default=str))
            except Exception:
                size = SUMMARIZE_MIN_CHARS
            if size >= SUMMARIZE_MIN_CHARS:
                return "summarize"
        return "finalize"

    def summarize_node(state: WorkerState) -> Dict[str, Any]:
        """Turn the raw tool payload into the step's answer.

        One extra model call: it sees the step instruction, the dependency
        summaries and a compacted copy of the tool result. Any failure keeps
        the previous behavior (compacted tool data becomes the output).
        """

        last = state.get("last_result")
        if last is None:
            return {}
        try:
            messages = build_summary_messages(
                state["step"],
                state.get("dependency_summaries") or {},
                last.tool_id,
                compact_tool_data(last.data),
            )
            decision = coerce_decision(llm.invoke(messages))
        except Exception:
            return {}
        if decision.action == "finalize" and (decision.final_answer or "").strip():
            return {"decision": decision}
        return {}

    def finalize_node(state: WorkerState) -> Dict[str, Any]:
        result = finalize_step(
            step=state["step"],
            error=state.get("error"),
            decision=state.get("decision"),
            tool_calls=state.get("tool_calls"),
            last_result=state.get("last_result"),
            semantic_attempts=int(state.get("semantic_attempts") or 0),
            selected_tool_ids=state.get("selected_tool_ids"),
            selected_toolkit_slugs=state.get("selected_toolkit_slugs"),
        )
        return {"step_result": result}

    builder = StateGraph(WorkerState)
    builder.add_node("load_profile", load_profile_node)
    builder.add_node("reason", reason_node)
    builder.add_node("act", act_node)
    builder.add_node("summarize", summarize_node)
    builder.add_node("finalize", finalize_node)
    builder.set_entry_point("load_profile")
    builder.add_edge("load_profile", "reason")
    builder.add_conditional_edges(
        "reason",
        route_after_reason,
        {"reason": "reason", "act": "act", "finalize": "finalize"},
    )
    builder.add_conditional_edges(
        "act",
        route_after_act,
        {"reason": "reason", "summarize": "summarize", "finalize": "finalize"},
    )
    builder.add_edge("summarize", "finalize")
    builder.add_edge("finalize", END)
    return builder.compile()


def run_worker_step(
    *,
    step: PlanStep,
    user_id: str,
    gateway: ToolGatewayProtocol,
    llm: Any,
    session_id: str = "",
    dependency_results: Optional[Mapping[str, StepResult]] = None,
    profile_loader: Callable[[str], AgentProfile] = load_agent_profile,
    selection_service: Optional["ToolSelectionService"] = None,
    semantic_retry_limit: int = SEMANTIC_RETRY_LIMIT,
    feedback: Optional[str] = None,
) -> StepResult:
    """Convenience runner returning the validated StepResult."""

    graph = build_worker_graph(
        gateway=gateway,
        llm=llm,
        profile_loader=profile_loader,
        selection_service=selection_service,
        semantic_retry_limit=semantic_retry_limit,
    )
    final_state = graph.invoke(
        initial_worker_state(
            step=step,
            user_id=user_id,
            session_id=session_id,
            dependency_results=dependency_results,
            feedback=feedback,
        ),
        config={"recursion_limit": 20},
    )
    result = final_state.get("step_result")
    if not isinstance(result, StepResult):
        raise RuntimeError("worker subgraph did not produce a StepResult")
    return result
