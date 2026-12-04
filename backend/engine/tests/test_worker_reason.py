import os
from unittest.mock import patch

from django.test import SimpleTestCase
from langchain_core.messages import AIMessage
from pydantic import ValidationError

from engine.tests.fakes import finalize, tool_call
from engine.worker.reason import (
    DEFAULT_WORKER_MODEL,
    WorkerDecision,
    coerce_decision,
    decide,
    resolve_worker_model,
)


class WorkerDecisionTests(SimpleTestCase):
    def test_call_tool_requires_tool_id(self):
        with self.assertRaises(ValidationError):
            WorkerDecision.model_validate({"action": "call_tool"})

    def test_finalize_requires_answer(self):
        with self.assertRaises(ValidationError):
            WorkerDecision.model_validate({"action": "finalize"})

    def test_valid_decisions(self):
        call = WorkerDecision.model_validate(tool_call("JIRA_CREATE_ISSUE", {}))
        done = WorkerDecision.model_validate(finalize("Done"))
        self.assertEqual(call.action, "call_tool")
        self.assertEqual(done.final_answer, "Done")

    def test_unknown_fields_are_forbidden(self):
        with self.assertRaises(ValidationError):
            WorkerDecision.model_validate(
                {"action": "finalize", "final_answer": "x", "surprise": 1}
            )

    def test_coercion_from_mapping_json_and_message(self):
        import json

        raw = tool_call("JIRA_CREATE_ISSUE", {})
        self.assertEqual(coerce_decision(raw).tool_id, "JIRA_CREATE_ISSUE")
        self.assertEqual(coerce_decision(json.dumps(raw)).action, "call_tool")
        self.assertEqual(
            coerce_decision(AIMessage(content=json.dumps(finalize("OK")))).action,
            "finalize",
        )

    def test_decide_validates_llm_output(self):
        class LLM:
            def invoke(self, messages):
                return {"action": "finalize", "final_answer": "OK"}

        self.assertEqual(decide([], LLM()).final_answer, "OK")

        class BadLLM:
            def invoke(self, messages):
                return {"action": "call_tool"}

        with self.assertRaises(ValueError):
            decide([], BadLLM())


class WorkerModelResolutionTests(SimpleTestCase):
    def test_worker_model_precedence(self):
        with patch.dict(
            os.environ,
            {"WORKER_MODEL": "worker-model", "GEMINI_MODEL": "legacy-model"},
            clear=False,
        ):
            self.assertEqual(resolve_worker_model(), "worker-model")
        with patch.dict(
            os.environ,
            {"WORKER_MODEL": "", "GEMINI_MODEL": "legacy-model"},
            clear=False,
        ):
            self.assertEqual(resolve_worker_model(), "legacy-model")
        with patch.dict(
            os.environ,
            {"WORKER_MODEL": "", "GEMINI_MODEL": ""},
            clear=False,
        ):
            self.assertEqual(resolve_worker_model(), DEFAULT_WORKER_MODEL)
