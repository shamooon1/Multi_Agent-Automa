import json

from django.test import SimpleTestCase

from engine.graph.schemas import StepResult, ToolCallRecord
from engine.graph.supervisor.reviewer import (
    JudgeDecision,
    ReviewResult,
    build_judge_messages,
    deterministic_review,
    required_data_keys,
    review_step,
)
from engine.tests.fakes import make_step


class FakeJudge:
    """Deterministic stand-in for the optional structured judge."""

    def __init__(self, output):
        self.output = output
        self.calls = []

    def invoke(self, messages):
        self.calls.append(messages)
        return self.output


def success_result(data=None, output="Completed", tool_calls=None):
    return StepResult(
        step_id="step-1",
        agent_id="it_agent",
        status="success",
        output=output,
        data=data or {},
        tool_calls=list(tool_calls or []),
    )


class DeterministicReviewTests(SimpleTestCase):
    def test_successful_result_with_no_contract_keys_passes(self):
        review = deterministic_review(make_step(), success_result())

        self.assertIsInstance(review, ReviewResult)
        self.assertTrue(review.passed)
        self.assertFalse(review.failed)

    def test_non_success_result_fails_with_actionable_feedback(self):
        result = StepResult(
            step_id="step-1",
            agent_id="it_agent",
            status="failed",
            error="tool failed",
        )

        review = deterministic_review(make_step(), result)

        self.assertFalse(review.passed)
        self.assertFalse(review.retryable)
        self.assertIn("status=failed", review.feedback)
        self.assertIn("unhandled_error:tool failed", review.feedback)

    def test_failed_tool_call_is_reported_and_retryable_after_success_result(self):
        result = success_result(
            tool_calls=[
                ToolCallRecord(
                    tool_id="JIRA_CREATE_ISSUE",
                    success=False,
                    error="invalid arguments: summary is required",
                )
            ]
        )

        review = deterministic_review(make_step(), result)

        self.assertFalse(review.passed)
        self.assertTrue(review.retryable)
        self.assertIn("tool_error:JIRA_CREATE_ISSUE", review.feedback)
        self.assertIn("summary is required", review.feedback)

    def test_missing_data_from_success_criteria_is_retryable(self):
        step = make_step(
            success_criteria=[
                "Return the created issue in `issue_id` and data.issue_url"
            ]
        )

        review = deterministic_review(step, success_result())

        self.assertFalse(review.passed)
        self.assertTrue(review.retryable)
        self.assertIn("missing_required_data:issue_id", review.feedback)
        self.assertIn("missing_required_data:issue_url", review.feedback)

    def test_explicit_required_data_keys_are_enforced(self):
        step = make_step(required_data_keys=["ticket.number"])
        result = success_result(data={"ticket": {"number": "KEY-1"}})

        self.assertEqual(required_data_keys(step), ["ticket.number"])
        self.assertTrue(deterministic_review(step, result).passed)

    def test_nested_required_data_key_is_reported_when_missing(self):
        step = make_step(required_data_keys=["ticket.number"])

        review = deterministic_review(step, success_result(data={"ticket": {}}))

        self.assertFalse(review.passed)
        self.assertIn("missing_required_data:ticket.number", review.feedback)


class OptionalJudgeTests(SimpleTestCase):
    def test_judge_is_not_called_when_deterministic_review_fails(self):
        judge = FakeJudge(JudgeDecision(passed=True))
        step = make_step(required_data_keys=["issue_id"])

        review = review_step(step, success_result(), judge)

        self.assertFalse(review.passed)
        self.assertEqual(judge.calls, [])

    def test_judge_rejection_returns_feedback_and_is_retryable(self):
        judge = FakeJudge(
            JudgeDecision(passed=False, feedback="The issue URL is missing.")
        )
        step = make_step()

        review = review_step(step, success_result(), judge)

        self.assertFalse(review.passed)
        self.assertTrue(review.retryable)
        self.assertFalse(review.deterministic)
        self.assertIn("issue URL is missing", review.feedback)

    def test_judge_can_reject_with_a_mapping_payload(self):
        judge = FakeJudge({"passed": False, "feedback": "No evidence recorded."})

        review = review_step(make_step(), success_result(), judge)

        self.assertFalse(review.passed)
        self.assertEqual(review.feedback, "No evidence recorded.")

    def test_judge_payload_is_limited_to_step_result_and_findings(self):
        judge = FakeJudge(JudgeDecision(passed=True, feedback="ok"))
        step = make_step(
            instruction="Create the Jira issue",
            success_criteria=["Issue exists"],
            required_data_keys=["issue_id"],
        )
        result = success_result(
            data={"issue_id": "KEY-1"},
            output="Created KEY-1",
        )

        review = review_step(step, result, judge)

        self.assertTrue(review.passed)
        payload = "\n".join(message.content for message in judge.calls[0])
        self.assertIn("Create the Jira issue", payload)
        self.assertIn("Issue exists", payload)
        self.assertIn("KEY-1", payload)
        self.assertNotIn("agent_profile", payload)
        self.assertNotIn("system_prompt", payload)
        self.assertNotIn("full_roster", payload)
        self.assertNotIn("risk_overrides", payload)

    def test_judge_build_messages_does_not_include_tool_execution_authority(self):
        messages = build_judge_messages(make_step(), success_result())

        system = messages[0].content
        self.assertIn("cannot authorize or execute tools", system)
        context = json.loads(messages[1].content.split("\n", 1)[1])
        self.assertNotIn("tool_ids", context)

    def test_judge_outage_does_not_override_deterministic_success(self):
        class BrokenJudge:
            def invoke(self, messages):
                raise RuntimeError("judge unavailable")

        review = review_step(make_step(), success_result(), BrokenJudge())

        self.assertTrue(review.passed)
        self.assertIn("judge_unavailable", review.feedback)
