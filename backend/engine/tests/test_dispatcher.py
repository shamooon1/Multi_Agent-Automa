from django.test import SimpleTestCase

from engine.graph.schemas import Budget, Plan, StepResult
from engine.graph.supervisor.dispatcher import dispatch_next
from engine.tests.fakes import make_step


def plan(*steps):
    return Plan(
        needs_clarification=False,
        clarification_question=None,
        unsupported_parts=[],
        steps=list(steps),
    )


def state(plan_value, results=None, attempts=None, current_step_ids=None, budget=None):
    return {
        "plan": plan_value,
        "results": results or {},
        "attempts": attempts or {},
        "current_step_ids": current_step_ids or [],
        "budget": budget or Budget(),
    }


def result(step_id, status="success", agent_id="it_agent", output="", data=None):
    return StepResult(
        step_id=step_id,
        agent_id=agent_id,
        status=status,
        output=output,
        data=data or {},
    )


class DispatcherTests(SimpleTestCase):
    def test_two_independent_steps_execute_in_planned_order(self):
        p = plan(make_step("step-1"), make_step("step-2"))

        first = dispatch_next(state(p))
        self.assertEqual(first.action, "run_step")
        self.assertEqual(first.step.id, "step-1")
        self.assertEqual(first.current_step_ids, ("step-1",))

        second = dispatch_next(
            state(p, results={"step-1": result("step-1", output="first")})
        )
        self.assertEqual(second.action, "run_step")
        self.assertEqual(second.step.id, "step-2")

    def test_dependent_step_waits_for_dependency_success(self):
        p = plan(
            make_step("step-1"),
            make_step("step-2", depends_on=["step-1"]),
        )

        first = dispatch_next(state(p))
        self.assertEqual(first.step.id, "step-1")

        blocked = dispatch_next(
            state(p, results={"step-1": result("step-1", status="failed")})
        )
        self.assertEqual(blocked.action, "aggregate")
        self.assertIn("step-2", blocked.skipped)

        with_success = dispatch_next(
            state(p, results={"step-1": result("step-1", status="success")})
        )
        self.assertEqual(with_success.action, "run_step")
        self.assertEqual(with_success.step.id, "step-2")

    def test_failed_dependency_skips_downstream_transitively(self):
        p = plan(
            make_step("step-1"),
            make_step("step-2", depends_on=["step-1"]),
            make_step("step-3", depends_on=["step-2"]),
        )
        decision = dispatch_next(
            state(p, results={"step-1": result("step-1", status="failed")})
        )

        self.assertEqual(decision.action, "aggregate")
        self.assertIn("step-2", decision.skipped)
        self.assertIn("step-3", decision.skipped)
        self.assertIn("step-1:failed", decision.skipped["step-2"].error)
        self.assertIn("step-2:skipped", decision.skipped["step-3"].error)

    def test_independent_ready_step_still_runs_while_downstream_is_skipped(self):
        p = plan(
            make_step("step-1"),
            make_step("step-2", depends_on=["step-1"]),
            make_step("step-3"),
        )
        decision = dispatch_next(
            state(p, results={"step-1": result("step-1", status="rejected")})
        )

        self.assertEqual(decision.action, "run_step")
        self.assertEqual(decision.step.id, "step-3")
        self.assertIn("step-2", decision.skipped)

    def test_no_ready_step_deadlock_is_blocked(self):
        p = plan(
            make_step("step-1", depends_on=["step-2"]),
            make_step("step-2", depends_on=["step-1"]),
        )
        decision = dispatch_next(state(p))

        self.assertEqual(decision.action, "blocked")
        self.assertIn("dependency_blocked", decision.reason)
        self.assertIn("step-1", decision.reason)
        self.assertIn("step-2", decision.reason)

    def test_completed_steps_are_never_rerun(self):
        p = plan(make_step("step-1"), make_step("step-2"))
        decision = dispatch_next(
            state(
                p,
                results={
                    "step-1": result("step-1"),
                    "step-2": result("step-2"),
                },
            )
        )

        self.assertEqual(decision.action, "aggregate")
        self.assertIsNone(decision.step)

    def test_unfinished_current_step_blocks_parallel_dispatch(self):
        p = plan(make_step("step-1"), make_step("step-2"))
        decision = dispatch_next(
            state(p, current_step_ids=["step-1"])
        )

        self.assertEqual(decision.action, "blocked")
        self.assertIn("step_in_progress:step-1", decision.reason)

    def test_plan_budget_is_enforced(self):
        p = plan(make_step("step-1"), make_step("step-2"))
        decision = dispatch_next(state(p, budget=Budget(max_steps=1)))

        self.assertEqual(decision.action, "blocked")
        self.assertIn("plan_exceeds_budget", decision.reason)

    def test_attempt_exhaustion_blocks_without_rerun(self):
        p = plan(make_step("step-1"))
        decision = dispatch_next(
            state(p, attempts={"step-1": 3}, budget=Budget(max_attempts_per_step=3))
        )

        self.assertEqual(decision.action, "blocked")
        self.assertIn("attempts_exhausted:step-1", decision.reason)
