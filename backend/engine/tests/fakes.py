"""Shared deterministic test doubles for Phase 2A tests."""

from typing import Any, Dict, Iterable, List, Optional

from engine.graph.schemas import PlanStep


class FakeDecisionLLM:
    """Returns queued WorkerDecision-like payloads and records invocations."""

    def __init__(self, outputs: Iterable[Any]) -> None:
        self.outputs: List[Any] = list(outputs)
        self.calls: List[Any] = []

    def invoke(self, messages: Any) -> Any:
        self.calls.append(messages)
        if not self.outputs:
            raise AssertionError("FakeDecisionLLM has no queued outputs")
        return self.outputs.pop(0)


def make_step(
    step_id: str = "step-1",
    agent_id: str = "it_agent",
    instruction: str = "Create the requested item",
    depends_on: Optional[List[str]] = None,
    success_criteria: Optional[List[str]] = None,
    required_data_keys: Optional[List[str]] = None,
    selected_tool_ids: Optional[List[str]] = None,
    selected_toolkit_slugs: Optional[List[str]] = None,
) -> PlanStep:
    return PlanStep(
        id=step_id,
        agent_id=agent_id,
        instruction=instruction,
        depends_on=depends_on if depends_on is not None else [],
        success_criteria=success_criteria
        if success_criteria is not None
        else ["The requested item exists"],
        required_data_keys=required_data_keys
        if required_data_keys is not None
        else [],
        selected_tool_ids=selected_tool_ids
        if selected_tool_ids is not None
        else [],
        selected_toolkit_slugs=selected_toolkit_slugs
        if selected_toolkit_slugs is not None
        else [],
    )


def tool_call(tool_id: str, arguments: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return {
        "action": "call_tool",
        "tool_id": tool_id,
        "arguments": arguments or {},
        "reasoning": "Using an allowlisted tool",
        "final_answer": None,
    }


def finalize(answer: str) -> Dict[str, Any]:
    return {
        "action": "finalize",
        "tool_id": None,
        "arguments": {},
        "reasoning": "The step is complete",
        "final_answer": answer,
    }
