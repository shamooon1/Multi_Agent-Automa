"""Pure-Python plan validation tests."""

from django.test import SimpleTestCase

from engine.graph.schemas import AgentDescriptor, Budget, Plan, PlanStep
from engine.graph.supervisor.validation import validate_plan

ROSTER = (
    AgentDescriptor(agent_id="it_agent", name="IT", description="Technical tasks"),
    AgentDescriptor(agent_id="hr_agent", name="HR", description="People tasks"),
)


def make_step(
    step_id,
    agent_id="it_agent",
    depends_on=None,
    instruction="Do the work",
    success_criteria=None,
):
    return PlanStep(
        id=step_id,
        agent_id=agent_id,
        instruction=instruction,
        depends_on=list(depends_on or []),
        success_criteria=list(success_criteria or ["Work completed"]),
    )


def make_plan(steps, needs_clarification=False, question=None, unsupported=None):
    return Plan(
        needs_clarification=needs_clarification,
        clarification_question=question,
        unsupported_parts=list(unsupported or []),
        steps=list(steps),
    )


class PlanValidationTests(SimpleTestCase):
    def test_valid_plan_has_no_errors(self):
        plan = make_plan([make_step("s1")])
        self.assertEqual(validate_plan(plan, ROSTER), [])

    def test_unknown_agent_is_rejected(self):
        plan = make_plan([make_step("s1", agent_id="ghost_agent")])
        self.assertIn("unknown_agent:ghost_agent", validate_plan(plan, ROSTER))

    def test_duplicate_step_id_is_rejected(self):
        plan = make_plan([make_step("s1"), make_step("s1")])
        self.assertIn("duplicate_step_id:s1", validate_plan(plan, ROSTER))

    def test_missing_dependency_is_rejected(self):
        plan = make_plan([make_step("s1", depends_on=["missing"])])
        self.assertIn("missing_dependency:s1->missing", validate_plan(plan, ROSTER))

    def test_self_dependency_is_rejected(self):
        plan = make_plan([make_step("s1", depends_on=["s1"])])
        self.assertIn("self_dependency:s1", validate_plan(plan, ROSTER))

    def test_cyclic_dependency_is_rejected(self):
        plan = make_plan(
            [
                make_step("s1", depends_on=["s2"]),
                make_step("s2", depends_on=["s1"]),
            ]
        )
        errors = validate_plan(plan, ROSTER)
        self.assertTrue(
            any(error.startswith("cyclic_dependency:") for error in errors),
            errors,
        )

    def test_empty_plan_without_explanation_is_rejected(self):
        self.assertIn("no_steps", validate_plan(make_plan([]), ROSTER))

    def test_clarification_plan_requires_a_question(self):
        plan = make_plan([], needs_clarification=True)
        self.assertIn(
            "missing_clarification_question", validate_plan(plan, ROSTER)
        )

    def test_clarification_plan_with_question_is_allowed(self):
        plan = make_plan(
            [], needs_clarification=True, question="Which repository should I use?"
        )
        self.assertEqual(validate_plan(plan, ROSTER), [])

    def test_unsupported_plan_without_steps_is_allowed(self):
        plan = make_plan([], unsupported=["Quantum mainframe access"])
        self.assertEqual(validate_plan(plan, ROSTER), [])

    def test_step_budget_is_enforced(self):
        plan = make_plan([make_step("s1"), make_step("s2")])
        errors = validate_plan(plan, ROSTER, Budget(max_steps=1))
        self.assertIn("too_many_steps:2>1", errors)
