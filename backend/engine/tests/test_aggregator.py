from django.test import SimpleTestCase

from engine.graph.schemas import Plan, StepResult
from engine.graph.supervisor.aggregator import aggregate_results
from engine.graph.supervisor.failure import build_failure_result
from engine.tests.fakes import make_step


def plan(*steps):
    return Plan(
        needs_clarification=False,
        clarification_question=None,
        unsupported_parts=[],
        steps=list(steps),
    )


class AggregatorTests(SimpleTestCase):
    def test_separates_completed_failed_rejected_and_skipped(self):
        p = plan(
            make_step("step-1"),
            make_step("step-2"),
            make_step("step-3"),
            make_step("step-4"),
            make_step("step-5"),
        )
        results = {
            "step-1": StepResult(
                step_id="step-1", agent_id="it_agent", status="success", output="Done"
            ),
            "step-2": StepResult(
                step_id="step-2",
                agent_id="it_agent",
                status="failed",
                error="Tool failed",
            ),
            "step-3": StepResult(
                step_id="step-3",
                agent_id="it_agent",
                status="rejected",
                error="Approval rejected",
            ),
            "step-4": StepResult(
                step_id="step-4",
                agent_id="it_agent",
                status="skipped",
                error="dependency_not_successful:step-1:failed",
            ),
        }

        aggregation = aggregate_results(p, results)

        self.assertEqual([r.step_id for r in aggregation.completed], ["step-1"])
        self.assertEqual([r.step_id for r in aggregation.failed], ["step-2"])
        self.assertEqual([r.step_id for r in aggregation.rejected], ["step-3"])
        self.assertEqual([r.step_id for r in aggregation.skipped], ["step-4"])
        self.assertEqual(aggregation.not_run, ("step-5",))
        self.assertIn("Completed:", aggregation.final_answer)
        self.assertIn("Failed:", aggregation.final_answer)
        self.assertIn("Rejected:", aggregation.final_answer)
        self.assertIn("Skipped:", aggregation.final_answer)
        self.assertIn("Not run (incomplete):", aggregation.final_answer)

    def test_never_claims_an_action_without_a_successful_result(self):
        p = plan(make_step("step-1"))
        aggregation = aggregate_results(
            p,
            {
                "step-1": StepResult(
                    step_id="step-1",
                    agent_id="it_agent",
                    status="failed",
                    output="Pretend the issue was created",
                    error="tool failed",
                )
            },
        )

        self.assertNotIn("Completed:", aggregation.final_answer)
        self.assertIn("Failed:", aggregation.final_answer)
        self.assertIn("Pretend the issue was created", aggregation.final_answer)

    def test_references_come_only_from_step_result_data(self):
        p = plan(make_step("step-1"), make_step("step-2"))
        aggregation = aggregate_results(
            p,
            {
                "step-1": StepResult(
                    step_id="step-1",
                    agent_id="it_agent",
                    status="success",
                    output="Created an issue",
                    data={
                        "issue_id": "KEY-1",
                        "url": "https://example.test/KEY-1",
                        "notes": "not a reference field",
                    },
                ),
                "step-2": StepResult(
                    step_id="step-2",
                    agent_id="it_agent",
                    status="success",
                    output="No structured references",
                ),
            },
        )

        self.assertIn("issue_id=KEY-1", aggregation.final_answer)
        self.assertIn("url=https://example.test/KEY-1", aggregation.final_answer)
        self.assertIn("No structured references", aggregation.final_answer)
        self.assertNotIn("KEY-1", aggregation.final_answer.split("step-2", 1)[1])

    def test_failure_builder_preserves_successful_steps(self):
        p = plan(make_step("step-1"), make_step("step-2"))
        failure = build_failure_result(
            p,
            {
                "step-1": StepResult(
                    step_id="step-1",
                    agent_id="it_agent",
                    status="success",
                    output="Created KEY-9",
                    data={"issue_id": "KEY-9"},
                )
            },
            "dependency_blocked:step-2",
        )

        self.assertEqual(failure.status, "failed")
        self.assertIn("Plan failed: dependency_blocked:step-2", failure.final_answer)
        self.assertIn("Created KEY-9", failure.final_answer)
        self.assertIn("Not run (incomplete):", failure.final_answer)
        self.assertEqual([r.step_id for r in failure.aggregation.completed], ["step-1"])
