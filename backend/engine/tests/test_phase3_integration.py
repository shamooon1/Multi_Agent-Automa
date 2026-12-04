import time

from django.test import SimpleTestCase

from engine.gateway.client import ToolExecutionResult
from engine.gateway.fakes import FakeGateway
from engine.gateway.idempotency import InMemoryIdempotencyStore
from engine.gateway.registry import ToolDefinition
from engine.graph.schemas import AgentDescriptor, Plan, StepResult, ToolCallRecord
from engine.graph.supervisor.aggregator import aggregate_results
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


def jira_tool() -> ToolDefinition:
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
        is_mutating=True,
    )


def profile() -> AgentProfile:
    return AgentProfile(
        agent_id="it_agent",
        name="IT & Engineering Agent",
        description="Handles engineering tasks",
        system_prompt="Be concise",
        model="gemini-3.5-flash-lite",
        tool_ids=(TOOL_ID,),
        risk_overrides={},
    )


def tool_success(data=None) -> ToolExecutionResult:
    return ToolExecutionResult(
        tool_id=TOOL_ID,
        toolkit="jira",
        success=True,
        data=data or {"issue_id": "KEY-1"},
    )


def tool_failure(error="provider failed") -> ToolExecutionResult:
    return ToolExecutionResult(
        tool_id=TOOL_ID,
        toolkit="jira",
        success=False,
        error=error,
    )


class FakeJudge:
    def __init__(self, passed=True, feedback="ok"):
        self.passed = passed
        self.feedback = feedback
        self.calls = []

    def invoke(self, messages):
        self.calls.append(messages)
        return {"passed": self.passed, "feedback": self.feedback}


class Phase3IntegrationTests(SimpleTestCase):
    def make_service(
        self,
        worker_runner,
        *,
        gateway=None,
        llm=None,
        judge=None,
        store=None,
    ):
        service = PlanRunService(
            worker_runner=worker_runner,
            gateway_factory=lambda: gateway or FakeGateway(tools=[jira_tool()]),
            llm_factory=lambda: llm or FakeDecisionLLM([]),
            profile_loader=lambda _: profile(),
            roster_loader=lambda: list(ROSTER),
            judge_llm_factory=(lambda: judge) if judge is not None else None,
            idempotency_store=store,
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

    def test_deterministic_review_failure_retries_with_feedback(self):
        feedback_seen = []

        def runner(**kwargs):
            step = kwargs["step"]
            feedback_seen.append(kwargs["feedback"])
            attempt = len(feedback_seen)
            return StepResult(
                step_id=step.id,
                agent_id=step.agent_id,
                status="success",
                output=f"attempt {attempt}",
                data={"issue_id": "KEY-1"} if attempt == 3 else {},
            )

        service = self.make_service(runner)
        snapshot = service.create_plan_run(
            session_id="session-retry",
            user_id="user-a",
            plan=plan(make_step(required_data_keys=["issue_id"])),
        )
        final = self.wait_for(service, snapshot["plan_run_id"])

        self.assertEqual(final["status"], "completed")
        self.assertEqual(final["attempts"]["step-1"], 3)
        self.assertEqual(final["results"]["step-1"]["status"], "success")
        self.assertIsNone(feedback_seen[0])
        self.assertIn("missing_required_data:issue_id", feedback_seen[1])
        self.assertIn("missing_required_data:issue_id", feedback_seen[2])
        self.assertIn("Completed:", final["final_answer"])

    def test_three_semantic_failures_terminate_with_actionable_failure(self):
        calls = []

        def runner(**kwargs):
            calls.append(kwargs["step"].id)
            return StepResult(
                step_id=kwargs["step"].id,
                agent_id=kwargs["step"].agent_id,
                status="success",
                output="I forgot the contract data",
            )

        service = self.make_service(runner)
        snapshot = service.create_plan_run(
            session_id="session-fail",
            user_id="user-a",
            plan=plan(make_step(required_data_keys=["issue_id"])),
        )
        final = self.wait_for(service, snapshot["plan_run_id"])

        self.assertEqual(len(calls), 3)
        self.assertEqual(final["attempts"]["step-1"], 3)
        self.assertEqual(final["results"]["step-1"]["status"], "failed")
        self.assertIn("review_failed:", final["results"]["step-1"]["error"])
        self.assertIn("missing_required_data:issue_id", final["results"]["step-1"]["error"])
        self.assertIn("Failed:", final["final_answer"])
        self.assertNotIn("Completed:", final["final_answer"])

    def test_successful_mutation_is_not_reexecuted_during_review_retry(self):
        gateway = FakeGateway(
            tools=[jira_tool()],
            script=[tool_success({"issue_id": "KEY-1"})],
        )
        llm = FakeDecisionLLM([tool_call(TOOL_ID, {"summary": "Create"})] * 3)
        service = self.make_service(
            run_worker_step,
            gateway=gateway,
            llm=llm,
        )
        snapshot = service.create_plan_run(
            session_id="session-idempotent",
            user_id="user-a",
            plan=plan(make_step(required_data_keys=["missing_key"])),
        )
        final = self.wait_for(service, snapshot["plan_run_id"])

        self.assertEqual(final["attempts"]["step-1"], 3)
        self.assertEqual(len(gateway.calls), 1)
        self.assertEqual(final["results"]["step-1"]["status"], "failed")
        self.assertIn("missing_required_data:missing_key", final["results"]["step-1"]["error"])

    def test_dependency_failure_skips_dependents(self):
        gateway = FakeGateway(
            tools=[jira_tool()],
            script=[tool_failure("provider failed")],
        )
        llm = FakeDecisionLLM([tool_call(TOOL_ID, {"summary": "Create"})])
        service = self.make_service(run_worker_step, gateway=gateway, llm=llm)
        snapshot = service.create_plan_run(
            session_id="session-dependency",
            user_id="user-a",
            plan=plan(
                make_step("step-1"),
                make_step("step-2", depends_on=["step-1"]),
            ),
        )
        final = self.wait_for(service, snapshot["plan_run_id"])

        self.assertEqual(len(gateway.calls), 1)
        self.assertEqual(final["results"]["step-1"]["status"], "failed")
        self.assertEqual(final["results"]["step-2"]["status"], "skipped")
        self.assertIn("dependency_not_successful:step-1:failed", final["results"]["step-2"]["error"])
        self.assertIn("Failed:", final["final_answer"])
        self.assertIn("Skipped:", final["final_answer"])

    def test_aggregator_does_not_claim_an_unconfirmed_mutation(self):
        step = make_step("step-1")
        result = StepResult(
            step_id="step-1",
            agent_id="it_agent",
            status="success",
            output="Created the issue",
            data={"issue_id": "KEY-1"},
            tool_calls=[
                ToolCallRecord(
                    tool_id=TOOL_ID,
                    success=True,
                    is_mutating=True,
                    idempotency_completed=False,
                )
            ],
        )

        aggregation = aggregate_results(plan(step), {"step-1": result})

        self.assertEqual(aggregation.completed, ())
        self.assertEqual([r.step_id for r in aggregation.failed], ["step-1"])
        self.assertNotIn("Completed:", aggregation.final_answer)
        self.assertIn("mutation_not_confirmed", aggregation.final_answer)

    def test_end_to_end_multi_step_plan_with_fake_gateway_and_judge(self):
        gateway = FakeGateway(
            tools=[jira_tool()],
            script=[
                tool_success({"issue_id": "KEY-1", "url": "https://example.test/KEY-1"}),
                tool_success({"comment_id": "COMMENT-1"}),
            ],
        )
        llm = FakeDecisionLLM(
            [
                tool_call(TOOL_ID, {"summary": "Create first"}),
                tool_call(TOOL_ID, {"summary": "Use first result"}),
            ]
        )
        judge = FakeJudge()
        store = InMemoryIdempotencyStore()
        service = self.make_service(
            run_worker_step,
            gateway=gateway,
            llm=llm,
            judge=judge,
            store=store,
        )
        snapshot = service.create_plan_run(
            session_id="session-e2e",
            user_id="user-a",
            plan=plan(
                make_step("step-1", required_data_keys=["issue_id"]),
                make_step(
                    "step-2",
                    depends_on=["step-1"],
                    required_data_keys=["comment_id"],
                ),
            ),
        )
        final = self.wait_for(service, snapshot["plan_run_id"])

        self.assertEqual(final["status"], "completed")
        self.assertEqual(final["results"]["step-1"]["status"], "success")
        self.assertEqual(final["results"]["step-2"]["status"], "success")
        self.assertEqual(final["attempts"], {"step-1": 1, "step-2": 1})
        self.assertEqual(len(gateway.calls), 2)
        self.assertEqual(len(judge.calls), 2)
        self.assertEqual(store.completed_count(), 2)
        self.assertIn("KEY-1", final["final_answer"])
        self.assertIn("COMMENT-1", final["final_answer"])
        second_prompt = "\n".join(message.content for message in llm.calls[1])
        self.assertIn("KEY-1", second_prompt)
