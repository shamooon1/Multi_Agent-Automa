import time

from django.test import SimpleTestCase

from engine.gateway.client import ToolExecutionResult
from engine.gateway.fakes import FakeGateway
from engine.gateway.registry import ToolDefinition
from engine.graph.schemas import AgentDescriptor, Plan, StepResult
from engine.services.plan_runs import PlanRunService
from engine.tests.fakes import FakeDecisionLLM, make_step, tool_call
from engine.worker.profile import AgentProfile
from engine.worker.subgraph import run_worker_step

TOOL_ID = "JIRA_CREATE_ISSUE"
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


def jira_tool():
    return ToolDefinition(
        tool_id=TOOL_ID,
        toolkit="jira",
        name="Create issue",
        description="Create a Jira issue",
        input_schema={
            "type": "object",
            "required": ["summary"],
            "properties": {"summary": {"type": "string"}},
        },
    )


def profile():
    return AgentProfile(
        agent_id="it_agent",
        name="IT & Engineering Agent",
        description="Handles engineering tasks",
        system_prompt="Be concise",
        model="gemini-3.5-flash-lite",
        tool_ids=(TOOL_ID,),
        risk_overrides={},
    )


class PlanRunServiceTests(SimpleTestCase):
    def make_service(self, worker_runner, gateway=None, llm=None):
        service = PlanRunService(
            worker_runner=worker_runner,
            gateway_factory=lambda: gateway or FakeGateway(tools=[jira_tool()]),
            llm_factory=lambda: llm or FakeDecisionLLM([]),
            profile_loader=lambda _: profile(),
            roster_loader=lambda: list(ROSTER),
            max_workers=2,
        )
        self.addCleanup(service.shutdown)
        return service

    def wait_for(self, service, plan_run_id, status="completed", timeout=3.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            snapshot = service.get_plan_run(plan_run_id)
            if snapshot["status"] == status:
                return snapshot
            time.sleep(0.01)
        self.fail(f"plan run {plan_run_id} never reached {status}")

    def test_two_independent_steps_execute_in_planned_order(self):
        calls = []

        def runner(**kwargs):
            step = kwargs["step"]
            calls.append(step.id)
            return StepResult(
                step_id=step.id,
                agent_id=step.agent_id,
                status="success",
                output=f"finished {step.id}",
            )

        service = self.make_service(runner)
        snapshot = service.create_plan_run(
            session_id="session-1",
            user_id="user-a",
            plan=plan(make_step("step-1"), make_step("step-2")),
        )
        final = self.wait_for(service, snapshot["plan_run_id"])

        self.assertEqual(calls, ["step-1", "step-2"])
        self.assertEqual(final["results"]["step-1"]["status"], "success")
        self.assertEqual(final["results"]["step-2"]["status"], "success")
        self.assertEqual(final["current_step_ids"], [])

    def test_dependent_step_receives_only_successful_dependency_data(self):
        seen = {}

        def runner(**kwargs):
            step = kwargs["step"]
            if step.id == "step-2":
                seen["dependencies"] = dict(kwargs["dependency_results"])
                seen["user_id"] = kwargs["user_id"]
                seen["session_id"] = kwargs["session_id"]
                return StepResult(
                    step_id=step.id,
                    agent_id=step.agent_id,
                    status="success",
                    output="used KEY-1",
                )
            return StepResult(
                step_id=step.id,
                agent_id=step.agent_id,
                status="success",
                output="created KEY-1",
                data={"issue_id": "KEY-1", "url": "https://example.test/KEY-1"},
            )

        service = self.make_service(runner)
        snapshot = service.create_plan_run(
            session_id="session-7",
            user_id="user-a",
            plan=plan(
                make_step("step-1"),
                make_step("step-2", depends_on=["step-1"]),
            ),
        )
        final = self.wait_for(service, snapshot["plan_run_id"])

        self.assertEqual(final["results"]["step-2"]["status"], "success")
        self.assertEqual(list(seen["dependencies"]), ["step-1"])
        self.assertEqual(seen["dependencies"]["step-1"].data["issue_id"], "KEY-1")
        self.assertEqual(seen["user_id"], "user-a")
        self.assertEqual(seen["session_id"], "session-7")

    def test_failed_dependency_marks_dependents_skipped(self):
        calls = []

        def runner(**kwargs):
            step = kwargs["step"]
            calls.append(step.id)
            return StepResult(
                step_id=step.id,
                agent_id=step.agent_id,
                status="failed",
                error="tool exploded",
            )

        service = self.make_service(runner)
        snapshot = service.create_plan_run(
            session_id="session-1",
            user_id="user-a",
            plan=plan(
                make_step("step-1"),
                make_step("step-2", depends_on=["step-1"]),
            ),
        )
        final = self.wait_for(service, snapshot["plan_run_id"])

        self.assertEqual(calls, ["step-1"])
        self.assertEqual(final["results"]["step-1"]["status"], "failed")
        self.assertEqual(final["results"]["step-2"]["status"], "skipped")
        self.assertIn("step-1:failed", final["results"]["step-2"]["error"])
        self.assertIn("Failed:", final["final_answer"])
        self.assertIn("Skipped:", final["final_answer"])

    def test_real_worker_path_preserves_user_and_session_identity(self):
        gateway = FakeGateway(
            tools=[jira_tool()],
            script=[
                ToolExecutionResult(
                    tool_id=TOOL_ID,
                    toolkit="jira",
                    success=True,
                    data={"issue_id": "KEY-1"},
                ),
                ToolExecutionResult(
                    tool_id=TOOL_ID,
                    toolkit="jira",
                    success=True,
                    data={"issue_id": "KEY-2"},
                ),
            ],
        )
        llm = FakeDecisionLLM(
            [
                tool_call(TOOL_ID, {"summary": "First"}),
                tool_call(TOOL_ID, {"summary": "Second"}),
            ]
        )
        service = self.make_service(
            run_worker_step,
            gateway=gateway,
            llm=llm,
        )
        snapshot = service.create_plan_run(
            session_id="session-identity",
            user_id="user-identity",
            plan=plan(make_step("step-1"), make_step("step-2")),
        )
        final = self.wait_for(service, snapshot["plan_run_id"])

        self.assertEqual(final["results"]["step-1"]["status"], "success")
        self.assertEqual(final["results"]["step-2"]["status"], "success")
        self.assertEqual(len(llm.calls), 2)
        self.assertTrue(gateway.calls)
        self.assertTrue(all(call["user_id"] == "user-identity" for call in gateway.calls))
        self.assertTrue(
            all(user == "user-identity" for user in gateway.listed_users)
        )

    def test_real_worker_prompt_includes_successful_dependency_data(self):
        gateway = FakeGateway(
            tools=[jira_tool()],
            script=[
                ToolExecutionResult(
                    tool_id=TOOL_ID,
                    toolkit="jira",
                    success=True,
                    data={"issue_id": "KEY-1", "url": "https://example.test/KEY-1"},
                ),
                ToolExecutionResult(
                    tool_id=TOOL_ID,
                    toolkit="jira",
                    success=True,
                    data={"issue_id": "KEY-2"},
                ),
            ],
        )
        llm = FakeDecisionLLM(
            [
                tool_call(TOOL_ID, {"summary": "Create first"}),
                tool_call(TOOL_ID, {"summary": "Use first result"}),
            ]
        )
        service = self.make_service(run_worker_step, gateway=gateway, llm=llm)
        snapshot = service.create_plan_run(
            session_id="session-1",
            user_id="user-a",
            plan=plan(
                make_step("step-1"),
                make_step("step-2", depends_on=["step-1"]),
            ),
        )
        final = self.wait_for(service, snapshot["plan_run_id"])

        self.assertEqual(final["status"], "completed")
        second_prompt = "\n".join(
            message.content for message in llm.calls[1]
        )
        self.assertIn("step-1", second_prompt)
        self.assertIn("KEY-1", second_prompt)
        self.assertIn("https://example.test/KEY-1", second_prompt)

    def test_cyclic_plan_is_rejected_before_enqueue(self):
        service = self.make_service(lambda **kwargs: None)

        with self.assertRaises(ValueError) as raised:
            service.create_plan_run(
                session_id="session-1",
                user_id="user-a",
                plan=plan(
                    make_step("step-1", depends_on=["step-2"]),
                    make_step("step-2", depends_on=["step-1"]),
                ),
            )

        self.assertIn("cyclic_dependency", str(raised.exception))
