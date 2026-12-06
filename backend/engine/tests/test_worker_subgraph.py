import json
import logging
from typing import Any

from django.test import TestCase

from engine.gateway.client import ToolExecutionResult
from engine.gateway.exceptions import ToolRateLimitError, ToolTimeoutError
from engine.gateway.fakes import FakeGateway
from engine.gateway.registry import ToolDefinition
from engine.gateway.resilience import CircuitBreaker, RetryPolicy, call_with_retry
from engine.graph.schemas import StepResult
from engine.models import Agent
from engine.tests.fakes import FakeDecisionLLM, finalize, make_step, tool_call
from engine.worker.subgraph import build_worker_graph, run_worker_step

TOOL_ID = "JIRA_CREATE_ISSUE"


def jira_tool(status: str = "active") -> ToolDefinition:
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
        schema_status=status,
    )


def tool_result(success: bool, data: Any = None, error: str = None):
    return ToolExecutionResult(
        tool_id=TOOL_ID,
        toolkit="jira",
        success=success,
        data=data,
        error=error,
    )


class RetryingFakeGateway:
    """Wrap FakeGateway with infrastructure retries for the worker test."""

    def __init__(self, inner: FakeGateway) -> None:
        self.inner = inner
        self.policy = RetryPolicy(
            max_attempts=3,
            base_delay=0.0,
            sleep=lambda _: None,
            random_fn=lambda: 0.0,
        )
        self.breaker = CircuitBreaker(failure_threshold=100)

    def list_tools(self, user_id, tool_slugs=None):
        return self.inner.list_tools(user_id, tool_slugs)

    def execute(self, user_id, tool_id, arguments, *, toolkit=None, **kwargs):
        return call_with_retry(
            lambda: self.inner.execute(
                user_id, tool_id, arguments, toolkit=toolkit, **kwargs
            ),
            toolkit=toolkit or "unknown",
            policy=self.policy,
            breaker=self.breaker,
        )


class WorkerSubgraphTests(TestCase):
    def test_one_step_worker_returns_valid_step_result(self):
        gateway = FakeGateway(
            tools=[jira_tool()], script=[tool_result(True, {"id": "KEY-1"})]
        )
        llm = FakeDecisionLLM([tool_call(TOOL_ID, {"summary": "Fix login"})])

        result = run_worker_step(
            step=make_step(), user_id="user-a", gateway=gateway, llm=llm
        )

        self.assertIsInstance(result, StepResult)
        self.assertEqual(result.step_id, "step-1")
        self.assertEqual(result.agent_id, "it_agent")
        self.assertEqual(result.status, "success")
        self.assertIn("KEY-1", result.output)
        self.assertEqual(len(result.tool_calls), 1)
        self.assertEqual(gateway.calls[0]["user_id"], "user-a")
        self.assertEqual(len(llm.calls), 1)

    def test_unknown_agent_fails_safely(self):
        gateway = FakeGateway(tools=[jira_tool()])
        llm = FakeDecisionLLM([])
        result = run_worker_step(
            step=make_step(agent_id="unknown_agent"),
            user_id="user-a",
            gateway=gateway,
            llm=llm,
        )
        self.assertEqual(result.status, "failed")
        self.assertIn("unknown or inactive", result.error)
        self.assertEqual(gateway.calls, [])
        self.assertEqual(len(llm.calls), 0)

    def test_inactive_agent_fails_safely(self):
        Agent.objects.filter(agent_id="it_agent").update(is_active=False)
        gateway = FakeGateway(tools=[jira_tool()])
        llm = FakeDecisionLLM([])
        result = run_worker_step(
            step=make_step(), user_id="user-a", gateway=gateway, llm=llm
        )
        self.assertEqual(result.status, "failed")
        self.assertIn("unknown or inactive", result.error)

    def test_tool_outside_whitelist_is_rejected(self):
        gateway = FakeGateway(tools=[jira_tool()])
        llm = FakeDecisionLLM([tool_call("GMAIL_SEND_EMAIL", {})])
        result = run_worker_step(
            step=make_step(), user_id="user-a", gateway=gateway, llm=llm
        )
        self.assertEqual(result.status, "failed")
        self.assertIn("tool_gate", result.error)
        self.assertEqual(gateway.calls, [])

    def test_invalid_schema_status_tool_is_rejected(self):
        gateway = FakeGateway(tools=[jira_tool(status="deprecated")])
        llm = FakeDecisionLLM([])
        result = run_worker_step(
            step=make_step(), user_id="user-a", gateway=gateway, llm=llm
        )
        self.assertEqual(result.status, "failed")
        self.assertIn("schema status", result.error)
        self.assertEqual(gateway.calls, [])

    def test_deprecated_tool_is_skipped_when_active_tools_remain(self):
        active = jira_tool()
        deprecated = jira_tool(status="deprecated").model_copy(
            update={"tool_id": "JIRA_FIND_USERS", "name": "Find users"}
        )
        gateway = FakeGateway(tools=[deprecated, active])
        llm = FakeDecisionLLM([finalize("done")])
        result = run_worker_step(
            step=make_step(), user_id="user-a", gateway=gateway, llm=llm
        )
        self.assertEqual(result.status, "success", result.error)

    def test_schema_error_then_corrected_call_succeeds(self):
        gateway = FakeGateway(
            tools=[jira_tool()],
            script=[
                tool_result(False, error="invalid arguments: schema for summary"),
                tool_result(True, {"id": "KEY-2"}),
            ],
        )
        llm = FakeDecisionLLM(
            [
                tool_call(TOOL_ID, {"summary": "First try"}),
                tool_call(TOOL_ID, {"summary": "Corrected"}),
            ]
        )
        result = run_worker_step(
            step=make_step(), user_id="user-a", gateway=gateway, llm=llm
        )
        self.assertEqual(result.status, "success")
        self.assertEqual(len(llm.calls), 2)
        self.assertEqual(len(gateway.calls), 2)
        self.assertEqual(gateway.calls[1]["arguments"]["summary"], "Corrected")

    def test_semantic_retry_cap_fails_safely(self):
        gateway = FakeGateway(
            tools=[jira_tool()],
            script=[
                tool_result(False, error="schema error"),
                tool_result(False, error="schema error"),
                tool_result(False, error="schema error"),
            ],
        )
        llm = FakeDecisionLLM([tool_call(TOOL_ID, {"summary": "x"})] * 3)
        result = run_worker_step(
            step=make_step(), user_id="user-a", gateway=gateway, llm=llm
        )
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.error, "semantic_retry_cap")
        self.assertEqual(len(llm.calls), 3)
        self.assertEqual(len(gateway.calls), 3)

    def test_timeout_and_429_retry_do_not_use_semantic_retries(self):
        inner = FakeGateway(
            tools=[jira_tool()],
            script=[
                ToolTimeoutError("timeout"),
                ToolRateLimitError("429"),
                tool_result(True, {"id": "KEY-3"}),
            ],
        )
        gateway = RetryingFakeGateway(inner)
        llm = FakeDecisionLLM([tool_call(TOOL_ID, {"summary": "Hi"})])

        result = run_worker_step(
            step=make_step(), user_id="user-a", gateway=gateway, llm=llm
        )

        self.assertEqual(result.status, "success")
        self.assertEqual(len(llm.calls), 1)
        self.assertEqual(len(inner.calls), 3)

    def test_no_secrets_in_result_or_logs(self):
        gateway = FakeGateway(
            tools=[jira_tool()],
            script=[tool_result(True, {"api_key": "SUPER_SECRET", "id": "KEY-4"})],
        )
        llm = FakeDecisionLLM([tool_call(TOOL_ID, {"summary": "Hi"})])

        records = []

        class Collector(logging.Handler):
            def emit(self, record):
                records.append(record.getMessage())

        handler = Collector()
        root = logging.getLogger()
        root.addHandler(handler)
        try:
            graph = build_worker_graph(gateway=gateway, llm=llm)
            final_state = graph.invoke(
                {
                    "session_id": "session-1",
                    "user_id": "user-a",
                    "step": make_step(),
                    "profile": None,
                    "registry": None,
                    "allowed_tools": [],
                    "dependency_summaries": {},
                    "messages": [],
                    "decision": None,
                    "feedback": None,
                    "semantic_attempts": 0,
                    "last_result": None,
                    "tool_calls": [],
                    "error": None,
                    "retry": False,
                    "step_result": None,
                }
            )
        finally:
            root.removeHandler(handler)

        serialized = json.dumps(final_state["step_result"].model_dump())
        self.assertNotIn("SUPER_SECRET", serialized)
        self.assertFalse(
            any("SUPER_SECRET" in message for message in records)
        )
