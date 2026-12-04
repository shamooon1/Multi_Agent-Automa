"""Planner tests with a deterministic offline LLM."""

import os
from unittest.mock import patch

from django.test import TestCase

from engine.graph.schemas import (
    AgentDescriptor,
    Budget,
    Plan,
    PlanStep,
)
from engine.graph.supervisor.planner import (
    DEFAULT_PLANNER_MODEL,
    build_structured_llm,
    plan_request,
    resolve_planner_model,
)
from engine.registry.agents import get_active_roster

ROSTER = (
    AgentDescriptor(agent_id="it_agent", name="IT", description="Technical tasks"),
    AgentDescriptor(agent_id="hr_agent", name="HR", description="People tasks"),
)


class FakeLLM:
    """Returns queued outputs and records the messages it was given."""

    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = []

    def invoke(self, messages):
        self.calls.append(list(messages))
        return self.outputs.pop(0)


def make_plan(
    steps=None,
    needs_clarification=False,
    question=None,
    unsupported=None,
):
    return Plan(
        needs_clarification=needs_clarification,
        clarification_question=question,
        unsupported_parts=list(unsupported or []),
        steps=list(
            steps
            if steps is not None
            else [
                PlanStep(
                    id="s1",
                    agent_id="it_agent",
                    instruction="Create the Jira issue",
                    depends_on=[],
                    success_criteria=["Issue exists"],
                )
            ]
        ),
    )


class PlannerTests(TestCase):
    def test_valid_plan_returns_planned_on_first_attempt(self):
        llm = FakeLLM([make_plan()])
        result = plan_request("Create a Jira ticket", ROSTER, llm=llm)
        self.assertTrue(result.ok)
        self.assertEqual(result.status, "planned")
        self.assertEqual(result.attempts, 1)
        self.assertEqual(result.errors, [])
        self.assertEqual(len(llm.calls), 1)

    def test_unknown_agent_is_reprompted_once_then_validated(self):
        bad_plan = Plan(
            needs_clarification=False,
            clarification_question=None,
            unsupported_parts=[],
            steps=[
                PlanStep(
                    id="s1",
                    agent_id="ghost_agent",
                    instruction="Do it",
                    depends_on=[],
                    success_criteria=["Done"],
                )
            ],
        )
        llm = FakeLLM([bad_plan, make_plan()])
        result = plan_request("Create a Jira ticket", ROSTER, llm=llm)
        self.assertTrue(result.ok)
        self.assertEqual(result.attempts, 2)
        self.assertEqual(result.plan.steps[0].agent_id, "it_agent")
        self.assertIn("unknown_agent:ghost_agent", llm.calls[1][-1].content)

    def test_missing_structured_output_fields_fail_safely(self):
        bad_output = {"needs_clarification": False, "unsupported_parts": []}
        llm = FakeLLM([bad_output, bad_output])
        result = plan_request(
            "Create a Jira ticket", ROSTER, llm=llm, budget=Budget(plan_attempts=2)
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "failed")
        self.assertIsNone(result.plan)
        self.assertEqual(result.attempts, 2)
        self.assertTrue(result.errors[0].startswith("schema_validation:"))
        self.assertIn("schema_validation:", llm.calls[1][-1].content)

    def test_ambiguous_request_requests_clarification(self):
        plan = make_plan(
            steps=[],
            needs_clarification=True,
            question="Which repository should I create the issue in?",
        )
        result = plan_request("Create an issue about the bug", ROSTER, llm=FakeLLM([plan]))
        self.assertTrue(result.ok)
        self.assertEqual(result.status, "awaiting_clarification")
        self.assertEqual(
            result.plan.clarification_question,
            "Which repository should I create the issue in?",
        )

    def test_unsupported_request_returns_unsupported_parts(self):
        plan = make_plan(
            steps=[],
            unsupported=["Deploy to the quantum mainframe"],
        )
        result = plan_request(
            "Deploy this to the quantum mainframe", ROSTER, llm=FakeLLM([plan])
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.status, "unsupported")
        self.assertEqual(result.plan.unsupported_parts, ["Deploy to the quantum mainframe"])
        self.assertEqual(result.plan.steps, [])

    def test_fewest_reasonable_steps_is_accepted(self):
        llm = FakeLLM([make_plan()])
        result = plan_request("Create one Jira ticket", ROSTER, llm=llm)
        self.assertEqual(len(result.plan.steps), 1)

    def test_model_context_contains_only_agent_id_name_description(self):
        roster = get_active_roster()
        llm = FakeLLM([make_plan()])
        plan_request("Create a Jira ticket", roster, llm=llm)
        content = "\n".join(message.content for message in llm.calls[0])
        for agent in roster:
            self.assertIn(agent.agent_id, content)
            self.assertIn(agent.name, content)
        self.assertNotIn("system_prompt", content.lower())
        self.assertNotIn("tool_ids", content)
        self.assertNotIn("GITHUB_CREATE", content)
        self.assertNotIn("require_approval", content)
        self.assertNotIn("gemini-3.5", content)


class PlannerModelResolutionTests(TestCase):
    def test_planner_model_env_is_primary(self):
        with patch.dict(
            os.environ,
            {
                "PLANNER_MODEL": "custom-planner-model",
                "GEMINI_MODEL": "legacy-gemini-model",
            },
        ):
            self.assertEqual(resolve_planner_model(), "custom-planner-model")

    def test_gemini_model_is_backwards_compatible_fallback(self):
        with patch.dict(
            os.environ,
            {
                "PLANNER_MODEL": "",
                "GEMINI_MODEL": "legacy-gemini-model",
            },
        ):
            self.assertEqual(resolve_planner_model(), "legacy-gemini-model")

    def test_default_is_a_non_deprecated_stable_model(self):
        with patch.dict(os.environ, {"PLANNER_MODEL": "", "GEMINI_MODEL": ""}):
            self.assertEqual(resolve_planner_model(), DEFAULT_PLANNER_MODEL)
        self.assertEqual(DEFAULT_PLANNER_MODEL, "gemini-3.5-flash-lite")

    def test_structured_llm_uses_planner_model_env(self):
        with (
            patch.dict(
                os.environ,
                {
                    "PLANNER_MODEL": "custom-planner-model",
                    "GEMINI_MODEL": "legacy-gemini-model",
                },
            ),
            patch(
                "engine.graph.supervisor.planner.ChatGoogleGenerativeAI"
            ) as llm_cls,
        ):
            build_structured_llm()

        self.assertEqual(
            llm_cls.call_args.kwargs["model"], "custom-planner-model"
        )
