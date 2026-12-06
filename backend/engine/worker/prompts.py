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

MAX_CONTEXT_CHARS = 6000  # per section (step / profile / dependencies)
MAX_TOOLS_CHARS = 16000
MAX_PARAM_DESCRIPTION_CHARS = 160
MAX_SUMMARY_CHARS = 4000
MAX_DATA_CHARS = 2000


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


def _compact_schema(schema: Any) -> Dict[str, Any]:
    """Keep what the model needs to build arguments; drop bulky metadata."""

    if not isinstance(schema, dict):
        return {}
    properties = schema.get("properties") or {}
    compact_props: Dict[str, Any] = {}
    if isinstance(properties, dict):
        for name, spec in properties.items():
            if not isinstance(spec, dict):
                continue
            item: Dict[str, Any] = {}
            for key in ("type", "enum", "default", "items"):
                if key in spec:
                    item[key] = spec[key]
            description = spec.get("description")
            if description:
                item["description"] = _trim(str(description), MAX_PARAM_DESCRIPTION_CHARS)
            compact_props[name] = item
    result: Dict[str, Any] = {"type": schema.get("type", "object")}
    if compact_props:
        result["properties"] = compact_props
    if schema.get("required"):
        result["required"] = schema["required"]
    return result


def serialize_tool(tool: ToolDefinition) -> Dict[str, Any]:
    """The only tool fields exposed to the model."""

    return {
        "tool_id": tool.tool_id,
        "toolkit": tool.toolkit,
        "name": tool.name,
        "description": _trim(tool.description or "", 400),
        "input_schema": _compact_schema(tool.input_schema),
    }


def _serialize_tools(tools: Sequence[ToolDefinition]) -> str:
    """Serialize tools within budget without ever producing broken JSON."""

    entries = [serialize_tool(tool) for tool in tools]
    text = json.dumps(entries, default=str)
    if len(text) <= MAX_TOOLS_CHARS:
        return text
    # Over budget: drop parameter descriptions, then trailing tools.
    for entry in entries:
        for spec in entry["input_schema"].get("properties", {}).values():
            spec.pop("description", None)
    while entries:
        text = json.dumps(entries, default=str)
        if len(text) <= MAX_TOOLS_CHARS:
            return text
        entries.pop()
    return "[]"


def build_worker_messages(
    step: PlanStep,
    profile: AgentProfile,
    allowed_tools: Sequence[ToolDefinition],
    dependency_summaries: Optional[Mapping[str, str]] = None,
    feedback: Optional[str] = None,
) -> list[BaseMessage]:
    """Build the tightly scoped model input for one worker step.

    The assigned step comes first and is trimmed on its own, so large tool
    schemas can never push the instruction out of the model's context.
    """

    step_json = _trim(
        json.dumps(step.model_dump(), default=str, sort_keys=True), MAX_CONTEXT_CHARS
    )
    profile_json = _trim(
        json.dumps(
            {
                "agent_id": profile.agent_id,
                "name": profile.name,
                "description": profile.description,
                "system_prompt": profile.system_prompt,
                "model": profile.model,
            },
            default=str,
        ),
        MAX_CONTEXT_CHARS,
    )
    deps_json = _trim(
        json.dumps(dict(dependency_summaries or {}), default=str), MAX_CONTEXT_CHARS
    )
    content = (
        "ASSIGNED STEP (do this now; the instruction is the task):\n"
        f"{step_json}\n\n"
        "RESULTS OF COMPLETED DEPENDENCY STEPS (use this data as input):\n"
        f"{deps_json}\n\n"
        f"AGENT PROFILE:\n{profile_json}\n\n"
        f"ALLOWED TOOLS:\n{_serialize_tools(allowed_tools)}\n\n"
        "Call a tool to carry out the instruction. Finalize only once the "
        "instruction is actually done, and put the concrete results (data, "
        "IDs, links) in final_answer. Do not reply that you are ready."
    )
    messages: list[BaseMessage] = [
        SystemMessage(content=WORKER_SYSTEM_PROMPT),
        HumanMessage(content=f"WORKER CONTEXT:\n{content}"),
    ]
    if feedback:
        messages.append(
            HumanMessage(content=f"CORRECTION FEEDBACK:\n{_trim(feedback, 800)}")
        )
    return messages


SUMMARY_SYSTEM_PROMPT = (
    "A tool has already been run for your assigned plan step. Write the step's "
    "result for a human reader from the tool data. Return a WorkerDecision "
    "with action='finalize' and the result in final_answer. Use only facts "
    "present in the tool data or dependency results; never invent values. "
    "Follow the instruction's format (e.g. a report, a list, a confirmation). "
    "Include useful links (html_url) when relevant; omit raw API metadata. "
    "Never include API keys, tokens, passwords or credentials."
)
MAX_SUMMARY_DATA_CHARS = 14000


def build_summary_messages(
    step: PlanStep,
    dependency_summaries: Mapping[str, str],
    tool_id: str,
    tool_data: Any,
) -> list[BaseMessage]:
    """Messages for the post-tool summarization call."""

    data = _trim(
        json.dumps(redact(tool_data), default=str), MAX_SUMMARY_DATA_CHARS
    )
    deps = _trim(json.dumps(dict(dependency_summaries), default=str), MAX_CONTEXT_CHARS)
    return [
        SystemMessage(content=SUMMARY_SYSTEM_PROMPT),
        HumanMessage(
            content=(
                f"INSTRUCTION:\n{step.instruction}\n\n"
                f"SUCCESS CRITERIA:\n{getattr(step, 'success_criteria', '') or ''}\n\n"
                f"DEPENDENCY RESULTS:\n{deps}\n\n"
                f"TOOL {tool_id} RESULT:\n{data}"
            )
        ),
    ]
