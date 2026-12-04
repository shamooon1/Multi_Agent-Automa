"""Restricted prompt context for a single PlanStep.

The worker model never receives the full roster, other steps, risk overrides or
connection details. It sees only the assigned step, its agent profile, its
allowed tools and summaries of completed dependencies.
"""

import json
from typing import Any, Dict, Mapping, Optional, Sequence

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from engine.gateway.registry import ToolDefinition
from engine.graph.schemas import PlanStep, StepResult
from engine.worker.finalize import redact
from engine.worker.profile import AgentProfile

WORKER_SYSTEM_PROMPT = (
    "You execute exactly one assigned plan step. "
    "Use only the allowed tools listed in the context. "
    "Return a WorkerDecision with action='call_tool' and valid arguments, or "
    "action='finalize' with a concise final_answer when the step is complete. "
    "If a tool reports a schema/argument error, correct the arguments. "
    "Never include API keys, tokens, passwords or credentials in any output."
)

MAX_CONTEXT_CHARS = 6000
MAX_SUMMARY_CHARS = 600
MAX_DATA_CHARS = 300


def _trim(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    return value[: limit - 3] + "..."


def build_dependency_summaries(
    results: Optional[Mapping[str, StepResult]] = None,
) -> Dict[str, str]:
    """Reduce prior step results to short, non-sensitive summaries."""

    summaries: Dict[str, str] = {}
    for step_id, result in (results or {}).items():
        output = _trim(result.output or "", MAX_SUMMARY_CHARS)
        summary = f"{result.status}: {output}".strip()
        if result.data:
            data = _trim(
                json.dumps(redact(result.data), default=str, sort_keys=True),
                MAX_DATA_CHARS,
            )
            summary = f"{summary} data: {data}".strip()
        summaries[step_id] = summary
    return summaries


def serialize_tool(tool: ToolDefinition) -> Dict[str, Any]:
    """The only tool fields exposed to the model."""

    return {
        "tool_id": tool.tool_id,
        "toolkit": tool.toolkit,
        "name": tool.name,
        "description": tool.description,
        "input_schema": tool.input_schema,
    }


def build_worker_messages(
    step: PlanStep,
    profile: AgentProfile,
    allowed_tools: Sequence[ToolDefinition],
    dependency_summaries: Optional[Mapping[str, str]] = None,
    feedback: Optional[str] = None,
) -> list[BaseMessage]:
    """Build the tightly scoped model input for one worker step."""

    context: Dict[str, Any] = {
        "plan_step": step.model_dump(),
        "agent_profile": {
            "agent_id": profile.agent_id,
            "name": profile.name,
            "description": profile.description,
            "system_prompt": profile.system_prompt,
            "model": profile.model,
        },
        "allowed_tools": [serialize_tool(tool) for tool in allowed_tools],
        "dependency_summaries": dict(dependency_summaries or {}),
    }
    payload = _trim(
        json.dumps(context, default=str, sort_keys=True), MAX_CONTEXT_CHARS
    )
    messages: list[BaseMessage] = [
        SystemMessage(content=WORKER_SYSTEM_PROMPT),
        HumanMessage(content=f"WORKER CONTEXT:\n{payload}"),
    ]
    if feedback:
        messages.append(
            HumanMessage(content=f"CORRECTION FEEDBACK:\n{_trim(feedback, 800)}")
        )
    return messages
