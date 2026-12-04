import time

from django.test import SimpleTestCase

from engine.graph.schemas import (
    AgentDescriptor,
    Budget,
    Plan,
    StepResult,
    TokenUsage,
    ToolCallRecord,
)
from engine.services.plan_runs import PlanRunService
from engine.tests.fakes import make_step

ROSTER = (
    AgentDescriptor(
        agent_id="it_agent",
        name="IT & Engineering Agent",
        description="Handles engineering tasks",
    ),
)


def plan(*steps):
    return Plan(
        needs_clarification=False,
        clarification_question=None,
        unsupported_parts=[],
        steps=list(steps),
    )


class PlanBudgetTests(SimpleTestCase):
    def make_service(self, worker_runner):
        service = PlanRunService(
            worker_runner=worker_runner,
            gateway_factory=lambda: None,
            llm_factory=lambda: None,
            profile_loader=lambda _: None,
            roster_loader=lambda: list(ROSTER),
            max_workers=2,
        )
        self.addCleanup(service.shutdown)
        return service

    def wait_for(self, service, plan_run_id, status="failed", timeout=3.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            snapshot = service.get_plan_run(plan_run_id)
            if snapshot["status"] == status:
                return snapshot
            time.sleep(0.01)
        self.fail(f"plan run {plan_run_id} never reached {status}")

    def test_max_steps_stops_before_any_worker_call(self):
        calls = []

        def runner(**kwargs):
            calls.append(kwargs["step"].id)
            return StepResult(
                step_id=kwargs["step"].id,
                agent_id=kwargs["step"].agent_id,
                status="success",
            )

        service = self.make_service(runner)
        snapshot = service.create_plan_run(
            session_id="session-1",
            user_id="user-a",
            plan=plan(make_step("step-1"), make_step("step-2")),
            budget=Budget(max_steps=1),
        )
        final = self.wait_for(service, snapshot["plan_run_id"])

        self.assertEqual(calls, [])
        self.assertEqual(final["status"], "failed")
        self.assertIn("max_steps", final["budget_exceeded"])
        self.assertIn("max_steps", final["final_answer"])
        self.assertEqual(final["results"]["step-1"]["status"], "skipped")
        self.assertEqual(final["results"]["step-2"]["status"], "skipped")

    def test_max_worker_calls_stops_before_the_next_worker(self):
        calls = []

        def runner(**kwargs):
            calls.append(kwargs["step"].id)
            return StepResult(
                step_id=kwargs["step"].id,
                agent_id=kwargs["step"].agent_id,
                status="success",
                output="finished",
            )

        service = self.make_service(runner)
        snapshot = service.create_plan_run(
            session_id="session-1",
            user_id="user-a",
            plan=plan(
                make_step("step-1"),
                make_step("step-2"),
                make_step("step-3"),
            ),
            budget=Budget(
                max_worker_calls=1,
                max_tool_calls=100,
                max_tokens=100000,
            ),
        )
        final = self.wait_for(service, snapshot["plan_run_id"])

        self.assertEqual(calls, ["step-1"])
        self.assertEqual(final["status"], "failed")
        self.assertEqual(final["worker_calls"], 1)
        self.assertIn("max_worker_calls(used=1,limit=1)", final["budget_exceeded"])
        self.assertEqual(final["results"]["step-1"]["status"], "success")
        self.assertEqual(final["results"]["step-2"]["status"], "skipped")
        self.assertIn("Completed:", final["final_answer"])
        self.assertIn("Skipped:", final["final_answer"])

    def test_max_tool_calls_is_recorded_after_an_overshooting_step(self):
        def runner(**kwargs):
            return StepResult(
                step_id=kwargs["step"].id,
                agent_id=kwargs["step"].agent_id,
                status="success",
                output="used two read-only calls",
                tool_calls=[
                    ToolCallRecord(tool_id="READ_ONE", success=True),
                    ToolCallRecord(tool_id="READ_TWO", success=True),
                ],
            )

        service = self.make_service(runner)
        snapshot = service.create_plan_run(
            session_id="session-1",
            user_id="user-a",
            plan=plan(make_step("step-1")),
            budget=Budget(
                max_worker_calls=10,
                max_tool_calls=1,
                max_tokens=100000,
            ),
        )
        final = self.wait_for(service, snapshot["plan_run_id"])

        self.assertEqual(final["status"], "failed")
        self.assertEqual(final["tool_calls"], 2)
        self.assertIn("max_tool_calls(used=2,limit=1)", final["budget_exceeded"])
        self.assertEqual(final["results"]["step-1"]["status"], "success")

    def test_token_budget_uses_estimated_fallback_marked_inexact(self):
        def runner(**kwargs):
            return StepResult(
                step_id=kwargs["step"].id,
                agent_id=kwargs["step"].agent_id,
                status="success",
                output="x" * 200,
            )

        service = self.make_service(runner)
        snapshot = service.create_plan_run(
            session_id="session-1",
            user_id="user-a",
            plan=plan(make_step("step-1")),
            budget=Budget(
                max_worker_calls=10,
                max_tool_calls=10,
                max_tokens=10,
            ),
        )
        final = self.wait_for(service, snapshot["plan_run_id"])

        self.assertEqual(final["status"], "failed")
        self.assertFalse(final["token_usage_exact"])
        self.assertGreater(final["tokens_used"], 10)
        self.assertIn("max_tokens", final["budget_exceeded"])
        self.assertIn("estimated=true", final["budget_exceeded"])

    def test_provider_reported_tokens_are_not_marked_estimated(self):
        def runner(**kwargs):
            return StepResult(
                step_id=kwargs["step"].id,
                agent_id=kwargs["step"].agent_id,
                status="success",
                output="done",
                token_usage=TokenUsage(total_tokens=50, estimated=False),
            )

        service = self.make_service(runner)
        snapshot = service.create_plan_run(
            session_id="session-1",
            user_id="user-a",
            plan=plan(make_step("step-1")),
            budget=Budget(
                max_worker_calls=10,
                max_tool_calls=10,
                max_tokens=10,
            ),
        )
        final = self.wait_for(service, snapshot["plan_run_id"])

        self.assertEqual(final["status"], "failed")
        self.assertTrue(final["token_usage_exact"])
        self.assertEqual(final["tokens_used"], 50)
        self.assertIn("max_tokens(used=50,limit=10)", final["budget_exceeded"])
        self.assertNotIn("estimated=true", final["budget_exceeded"])
