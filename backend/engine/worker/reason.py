"""Structured worker decisions."""

import json
import os
from typing import Any, Dict, List, Literal, Optional

from langchain_core.messages import BaseMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

DEFAULT_WORKER_MODEL = "gemini-3.5-flash-lite"


def resolve_worker_model() -> str:
    """Resolve the worker model without defaulting to a deprecated alias."""

    return (
        os.getenv("WORKER_MODEL")
        or os.getenv("GEMINI_MODEL")
        or DEFAULT_WORKER_MODEL
    )


class WorkerDecision(BaseModel):
    """The model's next action for one PlanStep."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["call_tool", "finalize"]
    tool_id: Optional[str] = None
    arguments: Dict[str, Any] = Field(default_factory=dict)
    reasoning: str = ""
    final_answer: Optional[str] = None

    @model_validator(mode="after")
    def _validate_action_payload(self) -> "WorkerDecision":
        if self.action == "call_tool" and not self.tool_id:
            raise ValueError("tool_id is required for call_tool")
        if self.action == "finalize" and not self.final_answer:
            raise ValueError("final_answer is required for finalize")
        return self


def build_structured_llm(
    model: Optional[str] = None,
    api_key: Optional[str] = None,
):
    """Build a Gemini LLM constrained to :class:`WorkerDecision`."""

    from engine.llm_fallbacks import with_model_fallbacks

    def build(name: str):
        kwargs: Dict[str, Any] = {"model": name, "temperature": 0}
        if api_key:
            kwargs["api_key"] = api_key
        return ChatGoogleGenerativeAI(**kwargs).with_structured_output(
            WorkerDecision, method="json_schema"
        )

    return with_model_fallbacks(model or resolve_worker_model(), build)


def coerce_decision(raw: Any) -> WorkerDecision:
    """Accept a contract instance, mapping, JSON string or AIMessage."""

    if isinstance(raw, WorkerDecision):
        return raw
    if isinstance(raw, dict):
        return WorkerDecision.model_validate(raw)
    if isinstance(raw, BaseMessage):
        return coerce_decision(raw.content)
    if isinstance(raw, str):
        return WorkerDecision.model_validate(json.loads(raw))
    raise TypeError(f"unsupported decision type: {type(raw).__name__}")


def decide(messages: List[BaseMessage], llm: Any) -> WorkerDecision:
    """Invoke an injected LLM and validate its structured output."""

    try:
        return coerce_decision(llm.invoke(messages))
    except (ValidationError, ValueError, TypeError) as exc:
        raise ValueError(f"invalid WorkerDecision: {exc}") from exc
