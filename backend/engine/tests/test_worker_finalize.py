import json

from django.test import SimpleTestCase

from engine.gateway.client import ToolExecutionResult
from engine.tests.fakes import finalize, make_step, tool_call
from engine.worker.finalize import (
    build_tool_call_record,
    finalize_step,
    redact,
    trim,
)
from engine.worker.reason import WorkerDecision


class RedactionTests(SimpleTestCase):
    def test_secret_like_keys_are_redacted_recursively(self):
        payload = {
            "result": {
                "api_key": "SUPER_SECRET",
                "nested": {
                    "access_token": "ABC123",
                    "visible": "ok",
                },
            }
        }
        cleaned = redact(payload)
        self.assertEqual(cleaned["result"]["api_key"], "[REDACTED]")
        self.assertEqual(
            cleaned["result"]["nested"]["access_token"], "[REDACTED]"
        )
        self.assertEqual(cleaned["result"]["nested"]["visible"], "ok")
        self.assertNotIn("SUPER_SECRET", json.dumps(cleaned))

    def test_inline_bearer_and_secret_values_are_redacted(self):
        text = "Authorization: Bearer SECRET123 password=hunter2 password-secret: abc"
        cleaned = redact(text)
        self.assertNotIn("SECRET123", cleaned)
        self.assertNotIn("hunter2", cleaned)
        self.assertIn("[REDACTED]", cleaned)

    def test_trim_bounds_long_values(self):
        self.assertEqual(trim("abc", 3), "abc")
        self.assertTrue(trim("x" * 100, 10).endswith("..."))
        self.assertLessEqual(len(trim("x" * 100, 10)), 10)


class FinalizeStepTests(SimpleTestCase):
    def test_success_from_tool_result_is_trimmed_and_redacted(self):
        result = ToolExecutionResult(
            tool_id="JIRA_CREATE_ISSUE",
            toolkit="jira",
            success=True,
            data={"api_key": "SUPER_SECRET", "issue": "KEY-1"},
        )
        decision = WorkerDecision.model_validate(
            tool_call("JIRA_CREATE_ISSUE", {"summary": "Hi"})
        )
        record = build_tool_call_record(decision, result)
        final = finalize_step(
            step=make_step(), decision=decision, last_result=result, tool_calls=[record]
        )
        serialized = json.dumps(final.model_dump())
        self.assertEqual(final.status, "success")
        self.assertEqual(final.step_id, "step-1")
        self.assertIn("KEY-1", final.output)
        self.assertNotIn("SUPER_SECRET", serialized)
        self.assertEqual(final.tool_calls[0].result["api_key"], "[REDACTED]")

    def test_finalize_answer_is_used_when_available(self):
        decision = WorkerDecision.model_validate(finalize("All done"))
        final = finalize_step(step=make_step(), decision=decision)
        self.assertEqual(final.status, "success")
        self.assertEqual(final.output, "All done")

    def test_error_produces_failed_result(self):
        final = finalize_step(
            step=make_step(), error="semantic_retry_cap", semantic_attempts=3
        )
        self.assertEqual(final.status, "failed")
        self.assertEqual(final.error, "semantic_retry_cap")

    def test_missing_success_payload_fails_safely(self):
        final = finalize_step(step=make_step())
        self.assertEqual(final.status, "failed")
        self.assertIn("without a successful tool result", final.error)
