"""Deterministic final-answer aggregation from validated StepResults."""

import re
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Tuple

from pydantic import ValidationError

from engine.graph.schemas import Plan, StepResult

REFERENCE_KEY_RE = re.compile(
    r"(?i)(^id$|_id$|^key$|_key$|^url$|_url$|^uri$|_uri$|^link$|_link$)"
)
MAX_REFERENCE_CHARS = 300
MAX_REFERENCES = 10
LINK_KEY_RE = re.compile(r"(?i)(^html_url$|^web_url$|^web_view_link$|^webviewlink$|^link$|^permalink$|_link$)")


@dataclass(frozen=True)
class Aggregation:
    """Separated step outcomes plus a deterministic final answer."""

    final_answer: str
    completed: Tuple[StepResult, ...]
    failed: Tuple[StepResult, ...]
    rejected: Tuple[StepResult, ...]
    skipped: Tuple[StepResult, ...]
    not_run: Tuple[str, ...]


def _short(value: Any, limit: int = 500) -> str:
    text = value if isinstance(value, str) else str(value)
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def _collect_references(value: Any) -> List[str]:
    references: List[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str) and REFERENCE_KEY_RE.search(key):
                if isinstance(item, (str, int, float, bool)):
                    references.append(
                        _short(f"{key}={item}", MAX_REFERENCE_CHARS)
                    )
                    continue
            references.extend(_collect_references(item))
    elif isinstance(value, (list, tuple)):
        for item in value:
            references.extend(_collect_references(item))
    return references


def _unique(values: Iterable[str]) -> List[str]:
    seen = set()
    result = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _validated_results(
    plan: Plan, results: Mapping[str, StepResult]
) -> Dict[str, StepResult]:
    validated: Dict[str, StepResult] = {}
    for step in plan.steps:
        raw = results.get(step.id)
        if raw is None:
            continue
        try:
            result = StepResult.model_validate(raw)
        except ValidationError:
            continue
        if result.step_id == step.id:
            validated[step.id] = result
    return validated


def _unconfirmed_mutation_ids(result: StepResult) -> List[str]:
    return [
        call.tool_id
        for call in result.tool_calls
        if call.is_mutating and not call.idempotency_completed
    ]


def _render_entry(step_id: str, result: StepResult) -> str:
    details = _short(result.output or result.error or "No details recorded.", 2000)
    line = f"- {step_id} ({result.agent_id}): {details}"
    all_refs = _unique(_collect_references(result.data))
    # Prefer human links (html_url etc.) over raw ids; keep the list short.
    links = [ref for ref in all_refs if LINK_KEY_RE.search(ref.split("=", 1)[0])]
    references = (links or all_refs)[:MAX_REFERENCES]
    if references:
        line += " References: " + ", ".join(references)
    return line


def aggregate_results(
    plan: Plan, results: Mapping[str, StepResult]
) -> Aggregation:
    """Render only outcomes backed by validated StepResult records."""

    validated = _validated_results(plan, results)
    ordered = [
        validated[step.id] for step in plan.steps if step.id in validated
    ]
    completed = tuple(
        r
        for r in ordered
        if r.status == "success" and not _unconfirmed_mutation_ids(r)
    )
    unconfirmed = tuple(
        r.model_copy(
            update={
                "status": "failed",
                "output": "",
                "error": "mutation_not_confirmed:"
                + ",".join(_unconfirmed_mutation_ids(r)),
            }
        )
        for r in ordered
        if r.status == "success" and _unconfirmed_mutation_ids(r)
    )
    failed = tuple(r for r in ordered if r.status == "failed") + unconfirmed
    rejected = tuple(r for r in ordered if r.status == "rejected")
    skipped = tuple(r for r in ordered if r.status == "skipped")
    not_run = tuple(step.id for step in plan.steps if step.id not in validated)

    sections: List[str] = []
    if completed:
        sections.append(
            "Completed:\n"
            + "\n".join(_render_entry(r.step_id, r) for r in completed)
        )
    if failed:
        sections.append(
            "Failed:\n" + "\n".join(_render_entry(r.step_id, r) for r in failed)
        )
    if rejected:
        sections.append(
            "Rejected:\n"
            + "\n".join(_render_entry(r.step_id, r) for r in rejected)
        )
    if skipped:
        sections.append(
            "Skipped:\n" + "\n".join(_render_entry(r.step_id, r) for r in skipped)
        )
    if not_run:
        sections.append("Not run (incomplete):\n" + "\n".join(f"- {sid}" for sid in not_run))
    if not sections:
        sections.append("No steps were executed.")

    return Aggregation(
        final_answer="\n\n".join(sections),
        completed=completed,
        failed=failed,
        rejected=rejected,
        skipped=skipped,
        not_run=not_run,
    )
