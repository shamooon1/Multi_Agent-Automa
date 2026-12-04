from django.test import SimpleTestCase

from engine.gateway.client import ToolExecutionResult
from engine.gateway.exceptions import (
    ToolArgumentError,
    ToolNotAllowedError,
    ToolSchemaStatusError,
)
from engine.gateway.fakes import FakeGateway
from engine.gateway.registry import ToolDefinition, ToolRegistry
from engine.tests.fakes import tool_call
from engine.worker.act import execute_decision, is_semantic_schema_error
from engine.worker.reason import WorkerDecision

TOOL_ID = "JIRA_CREATE_ISSUE"


def registry(status="active"):
    tool = ToolDefinition(
        tool_id=TOOL_ID,
        toolkit="jira",
        name="Create issue",
        description="Create a Jira issue",
        input_schema={
            "type": "object",
            "required": ["summary"],
            "properties": {"summary": {"type": "string"}},
        },
        schema_status=status,
    )
    return ToolRegistry([tool]) if status == "active" else tool


class ArgumentShapeTests(SimpleTestCase):
    def test_missing_required_field_is_semantic(self):
        decision = WorkerDecision.model_validate(tool_call(TOOL_ID, {}))
        with self.assertRaises(ToolArgumentError):
            execute_decision(
                decision=decision,
                registry=registry(),
                gateway=FakeGateway(),
                user_id="user-a",
            )

    def test_wrong_type_is_semantic(self):
        decision = WorkerDecision.model_validate(
            tool_call(TOOL_ID, {"summary": 123})
        )
        with self.assertRaises(ToolArgumentError):
            execute_decision(
                decision=decision,
                registry=registry(),
                gateway=FakeGateway(),
                user_id="user-a",
            )

    def test_schema_error_classification(self):
        self.assertTrue(is_semantic_schema_error("invalid arguments: schema"))
        self.assertTrue(is_semantic_schema_error("Validation failed"))
        self.assertFalse(is_semantic_schema_error("429 rate limited"))
        self.assertFalse(is_semantic_schema_error(None))


class ExecuteDecisionTests(SimpleTestCase):
    def test_outside_whitelist_is_rejected_before_gateway_call(self):
        gateway = FakeGateway()
        decision = WorkerDecision.model_validate(tool_call("GMAIL_SEND_EMAIL", {}))
        with self.assertRaises(ToolNotAllowedError):
            execute_decision(
                decision=decision,
                registry=registry(),
                gateway=gateway,
                user_id="user-a",
            )
        self.assertEqual(gateway.calls, [])

    def test_deprecated_tool_is_rejected_before_gateway_call(self):
        gateway = FakeGateway()
        dep_tool = registry("deprecated")
        bad_registry = ToolRegistry([])
        bad_registry._by_id[TOOL_ID] = dep_tool
        decision = WorkerDecision.model_validate(tool_call(TOOL_ID, {}))
        with self.assertRaises(ToolSchemaStatusError):
            execute_decision(
                decision=decision,
                registry=bad_registry,
                gateway=gateway,
                user_id="user-a",
            )
        self.assertEqual(gateway.calls, [])

    def test_valid_call_passes_explicit_user(self):
        gateway = FakeGateway(
            script=[
                ToolExecutionResult(
                    tool_id=TOOL_ID, toolkit="jira", success=True, data={"id": "1"}
                )
            ]
        )
        decision = WorkerDecision.model_validate(
            tool_call(TOOL_ID, {"summary": "Hello"})
        )
        result = execute_decision(
            decision=decision,
            registry=registry(),
            gateway=gateway,
            user_id="user-b",
        )
        self.assertTrue(result.success)
        self.assertEqual(gateway.calls[0]["user_id"], "user-b")
