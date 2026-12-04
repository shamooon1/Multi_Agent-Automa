"""Evaluate golden routing prompts against the Phase 1 Supervisor planner.

By default this runs fully offline with a deterministic mock LLM so it can be
used in CI without API keys. Pass ``--live`` to call the configured Gemini model
through ``build_structured_llm()`` instead.

Usage (from the repository root)::

    backend\\venv\\Scripts\\python.exe backend\\engine\\tests\\evaluate_routing.py
    backend\\venv\\Scripts\\python.exe backend\\engine\\tests\\evaluate_routing.py --live
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings")

import django  # noqa: E402

django.setup()

from engine.graph.schemas import Plan, PlanStep  # noqa: E402
from engine.graph.supervisor.planner import (  # noqa: E402
    build_structured_llm,
    plan_request,
)
from engine.registry.agents import get_active_roster  # noqa: E402

# Ordered keyword rules for the offline mock router. First match wins.
AGENT_KEYWORDS = (
    (
        "it_agent",
        (
            "jira",
            "github",
            "pull request",
            "release notes",
            "notion bug",
            "refactor",
            "login endpoint",
            "failing test",
        ),
    ),
    (
        "hr_agent",
        (
            "holiday",
            "employee handbook",
            "onboarding",
            "benefits",
            "all-hands",
            "email to the team",
            "agenda",
        ),
    ),
    (
        "crm_agent",
        (
            "hubspot",
            "salesforce",
            "lead",
            "deal",
            "crm",
            "opportunity",
            "spreadsheet",
            "whatsapp follow-up",
        ),
    ),
    (
        "sales_agent",
        (
            "linkedin",
            "slack",
            "pricing sheet",
            "whatsapp",
            "webinar",
            "canva",
            "campaign",
            "prospect",
            "demo recap",
        ),
    ),
    (
        "knowledge_agent",
        (
            "knowledge base",
            "internal docs",
            "internal guidance",
            "financial report",
            "competitor",
            "company policy",
            "incident response policy",
            "data retention",
        ),
    ),
    (
        "utility_agent",
        ("calculate", "convert", "format", "average", "round", "percent"),
    ),
)


def heuristic_agent(prompt: str) -> Optional[str]:
    """Return a deterministic agent id for offline evaluation."""

    lowered = prompt.lower()
    for agent_id, keywords in AGENT_KEYWORDS:
        if any(keyword in lowered for keyword in keywords):
            return agent_id
    return None


def extract_request_text(messages: List[Any]) -> str:
    """Return only the user request, excluding the serialized agent roster."""

    content = messages[1].content
    marker = "USER REQUEST:\n"
    return content.split(marker, 1)[1] if marker in content else content


class MockRouterLLM:
    """Offline LLM stand-in that emits a valid Plan with one routed step."""

    def __init__(self, explicit_agent: Optional[str] = None):
        self.explicit_agent = explicit_agent

    def invoke(self, messages: List[Any]) -> Plan:
        request_text = extract_request_text(messages)
        agent_id = self.explicit_agent or heuristic_agent(request_text) or "utility_agent"
        return Plan(
            needs_clarification=False,
            clarification_question=None,
            unsupported_parts=[],
            steps=[
                PlanStep(
                    id="s1",
                    agent_id=agent_id,
                    instruction=request_text.strip(),
                    depends_on=[],
                    success_criteria=["Task completed"],
                )
            ],
        )


def load_cases(path: Path) -> List[Dict[str, Any]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    cases = data.get("cases") if isinstance(data, dict) else None
    if not isinstance(cases, list) or not cases:
        raise ValueError(f"no cases found in {path}")
    return cases


def evaluate(path: Path, live: bool = False) -> Dict[str, Any]:
    cases = load_cases(path)
    roster = get_active_roster()
    if not roster:
        raise RuntimeError(
            "No active agents found. Run 'manage.py migrate engine' before evaluating."
        )

    rows: List[Dict[str, Any]] = []
    for case in cases:
        llm = build_structured_llm() if live else MockRouterLLM()
        try:
            result = plan_request(case["prompt"], roster, llm=llm)
            predicted = (
                result.plan.steps[0].agent_id
                if result.ok and result.plan and result.plan.steps
                else None
            )
            rows.append(
                {
                    "id": case["id"],
                    "expected_agent": case["expected_agent"],
                    "predicted_agent": predicted,
                    "schema_valid": result.ok,
                    "status": result.status,
                    "errors": result.errors,
                    "correct": predicted == case["expected_agent"],
                }
            )
        except Exception as exc:  # keep the suite running and report the failure
            rows.append(
                {
                    "id": case["id"],
                    "expected_agent": case["expected_agent"],
                    "predicted_agent": None,
                    "schema_valid": False,
                    "status": "error",
                    "errors": [f"{type(exc).__name__}: {exc}"],
                    "correct": False,
                }
            )

    total = len(rows)
    schema_valid = sum(1 for row in rows if row["schema_valid"])
    correct = sum(1 for row in rows if row["correct"])
    return {
        "mode": "live" if live else "offline-mock",
        "total": total,
        "schema_valid": schema_valid,
        "schema_adherence": round(schema_valid / total, 4) if total else 0.0,
        "routed_correctly": correct,
        "routing_accuracy": round(correct / total, 4) if total else 0.0,
        "by_agent": {
            agent.agent_id: {
                "total": sum(
                    1 for row in rows if row["expected_agent"] == agent.agent_id
                ),
                "correct": sum(
                    1
                    for row in rows
                    if row["expected_agent"] == agent.agent_id and row["correct"]
                ),
            }
            for agent in roster
        },
        "failures": [row for row in rows if not row["correct"]],
        "cases": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--golden",
        type=Path,
        default=Path(__file__).resolve().parent / "golden" / "prompts.yaml",
        help="Path to the golden prompts YAML file.",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Use the configured Gemini model instead of the offline mock router.",
    )
    parser.add_argument(
        "--verbose", action="store_true", help="Include all case results in the report."
    )
    args = parser.parse_args()

    report = evaluate(args.golden, live=args.live)
    if not args.verbose:
        report.pop("cases", None)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["routing_accuracy"] == 1.0 and report["schema_adherence"] == 1.0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
