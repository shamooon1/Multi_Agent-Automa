"""Pydantic contracts for the Phase 1 Supervisor planner."""

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class Budget(BaseModel):
    """Execution budgets initialized during ingest.

    ``max_worker_calls`` and ``max_tool_calls`` are checked before the next
    dispatch. ``max_tokens`` uses provider-reported usage when a StepResult
    carries it, otherwise the documented character-based fallback in the plan
    run service.
    """

    model_config = ConfigDict(extra="forbid")

    max_prompt_chars: int = Field(default=8000, gt=0)
    max_steps: int = Field(default=12, gt=0)
    plan_attempts: int = Field(default=2, gt=0)
    max_attempts_per_step: int = Field(default=3, gt=0)
    max_worker_calls: int = Field(default=64, gt=0)
    max_tool_calls: int = Field(default=64, gt=0)
    max_tokens: int = Field(default=200000, gt=0)


class AgentDescriptor(BaseModel):
    """The only agent fields the planner model is allowed to see."""

    model_config = ConfigDict(extra="forbid")

    agent_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    # Slugs of the apps (Composio toolkits) this agent may use, e.g.
    # ["github", "jira"]. Empty means the agent works without app tools.
    toolkits: List[str] = Field(default_factory=list)


class PlanStep(BaseModel):
    """A single Supervisor-assigned sub-task."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    agent_id: str = Field(min_length=1)
    instruction: str = Field(min_length=1)
    depends_on: List[str]
    success_criteria: List[str]
    required_data_keys: List[str] = Field(default_factory=list)
    selected_tool_ids: List[str] = Field(default_factory=list)
    selected_toolkit_slugs: List[str] = Field(default_factory=list)


class Plan(BaseModel):
    """Validated structured output of the Supervisor planner."""

    model_config = ConfigDict(extra="forbid")

    needs_clarification: bool
    clarification_question: Optional[str] = None
    unsupported_parts: List[str]
    steps: List[PlanStep]


class TokenUsage(BaseModel):
    """Provider-reported token usage, or a clearly marked local estimate."""

    model_config = ConfigDict(extra="forbid")

    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    estimated: bool = False


class ToolCallRecord(BaseModel):
    """Contract for one worker tool invocation and its safety metadata."""

    model_config = ConfigDict(extra="forbid")

    tool_id: str = Field(min_length=1)
    arguments: Dict[str, Any] = Field(default_factory=dict)
    result: Optional[Any] = None
    error: Optional[str] = None
    success: bool = True
    is_mutating: bool = False
    idempotency_key: Optional[str] = None
    idempotency_completed: bool = False


class StepResult(BaseModel):
    """Contract for a validated worker step result."""

    model_config = ConfigDict(extra="forbid")

    step_id: str = Field(min_length=1)
    agent_id: str = Field(min_length=1)
    status: Literal["success", "failed", "rejected", "skipped"] = "success"
    output: str = ""
    data: Dict[str, Any] = Field(default_factory=dict)
    tool_calls: List[ToolCallRecord] = Field(default_factory=list)
    error: Optional[str] = None
    token_usage: Optional[TokenUsage] = None
    selected_tool_ids: List[str] = Field(default_factory=list)
    selected_toolkit_slugs: List[str] = Field(default_factory=list)


class PlanningResult(BaseModel):
    """Outcome of the planner after schema and pure-Python validation."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    status: Literal["planned", "awaiting_clarification", "unsupported", "failed"]
    plan: Optional[Plan] = None
    attempts: int = 0
    errors: List[str] = Field(default_factory=list)
    # Human-readable notes about automatic fixes, e.g. rerouted steps.
    notes: List[str] = Field(default_factory=list)
