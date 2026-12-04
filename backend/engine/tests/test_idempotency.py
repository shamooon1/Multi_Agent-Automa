from django.test import SimpleTestCase, TestCase

from engine.gateway.client import ToolExecutionResult
from engine.gateway.fakes import FakeGateway
from engine.gateway.idempotency import (
    DjangoIdempotencyStore,
    IdempotencyInProgressError,
    IdempotentToolGateway,
    InMemoryIdempotencyStore,
    arguments_hash,
    build_idempotency_key,
    normalize_arguments,
)
from engine.gateway.registry import ToolDefinition
from engine.models import IdempotencyRecord

MUTATING_TOOL = "JIRA_CREATE_ISSUE"
READ_ONLY_TOOL = "GITHUB_GET_A_REPOSITORY"


def mutating_tool() -> ToolDefinition:
    return ToolDefinition(
        tool_id=MUTATING_TOOL,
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


def read_only_tool() -> ToolDefinition:
    return ToolDefinition(
        tool_id=READ_ONLY_TOOL,
        toolkit="github",
        name="Get repository",
        description="Read one repository",
        input_schema={"type": "object"},
        is_mutating=False,
    )


def success(data=None, tool_id=MUTATING_TOOL) -> ToolExecutionResult:
    return ToolExecutionResult(
        tool_id=tool_id,
        toolkit="test",
        success=True,
        data=data or {"issue_id": "KEY-1"},
    )


def failure(tool_id=MUTATING_TOOL) -> ToolExecutionResult:
    return ToolExecutionResult(
        tool_id=tool_id,
        toolkit="test",
        success=False,
        error="temporary provider failure",
    )


class IdempotencyKeyTests(SimpleTestCase):
    def test_key_is_stable_and_has_sha256_shape(self):
        first = build_idempotency_key("session-1", "step-1", MUTATING_TOOL, {"a": 1})
        second = build_idempotency_key(
            "session-1", "step-1", MUTATING_TOOL, {"a": 1}
        )

        self.assertEqual(first, second)
        self.assertEqual(len(first), 64)
        self.assertTrue(all(char in "0123456789abcdef" for char in first))

    def test_argument_order_does_not_change_the_key(self):
        first = build_idempotency_key(
            "session-1", "step-1", MUTATING_TOOL, {"a": 1, "b": 2}
        )
        second = build_idempotency_key(
            "session-1", "step-1", MUTATING_TOOL, {"b": 2, "a": 1}
        )

        self.assertEqual(first, second)

    def test_different_normalized_arguments_create_a_different_key(self):
        first = build_idempotency_key(
            "session-1", "step-1", MUTATING_TOOL, {"summary": "one"}
        )
        second = build_idempotency_key(
            "session-1", "step-1", MUTATING_TOOL, {"summary": "two"}
        )

        self.assertNotEqual(first, second)

    def test_session_step_and_tool_are_part_of_the_key(self):
        base = build_idempotency_key(
            "session-1", "step-1", MUTATING_TOOL, {"summary": "one"}
        )

        self.assertNotEqual(
            base,
            build_idempotency_key(
                "session-2", "step-1", MUTATING_TOOL, {"summary": "one"}
            ),
        )
        self.assertNotEqual(
            base,
            build_idempotency_key(
                "session-1", "step-2", MUTATING_TOOL, {"summary": "one"}
            ),
        )
        self.assertNotEqual(
            base,
            build_idempotency_key(
                "session-1", "step-1", READ_ONLY_TOOL, {"summary": "one"}
            ),
        )

    def test_normalization_redacts_secret_values(self):
        normalized = normalize_arguments(
            {"summary": "hello", "api_key": "SUPER_SECRET"}
        )

        self.assertEqual(normalized["api_key"], "[REDACTED]")
        self.assertNotIn("SUPER_SECRET", str(normalized))


class InMemoryStoreTests(SimpleTestCase):
    def test_begin_complete_and_reuse_outcome(self):
        store = InMemoryIdempotencyStore()
        key = build_idempotency_key("s", "p", MUTATING_TOOL, {"summary": "x"})
        result = success()

        first = store.begin(
            key,
            session_id="s",
            step_id="p",
            tool_name=MUTATING_TOOL,
            arguments_hash="a" * 64,
        )
        self.assertTrue(first.acquired)

        pending = store.begin(
            key,
            session_id="s",
            step_id="p",
            tool_name=MUTATING_TOOL,
            arguments_hash="a" * 64,
        )
        self.assertTrue(pending.in_progress)

        store.complete(key, result)
        completed = store.begin(
            key,
            session_id="s",
            step_id="p",
            tool_name=MUTATING_TOOL,
            arguments_hash="a" * 64,
        )

        self.assertIsNotNone(completed.completed)
        self.assertTrue(completed.completed.idempotency_completed)
        self.assertEqual(completed.completed.idempotency_key, key)
        self.assertEqual(store.completed_count(), 1)


class IdempotentGatewayTests(SimpleTestCase):
    def make_gateway(self, tools, script=None):
        fake = FakeGateway(tools=tools, script=script, default_result=success())
        store = InMemoryIdempotencyStore()
        gateway = IdempotentToolGateway(
            fake, store, session_id="session-1", step_id="step-1"
        )
        gateway.list_tools(user_id="user-a", tool_slugs=[t.tool_id for t in tools])
        return fake, store, gateway

    def test_mutating_call_executes_once_and_reuses_completed_outcome(self):
        fake, store, gateway = self.make_gateway([mutating_tool()])

        first = gateway.execute(
            user_id="user-a",
            tool_id=MUTATING_TOOL,
            arguments={"summary": "Create it"},
            toolkit="jira",
        )
        second = gateway.execute(
            user_id="user-a",
            tool_id=MUTATING_TOOL,
            arguments={"summary": "Create it"},
            toolkit="jira",
        )

        self.assertEqual(len(fake.calls), 1)
        self.assertTrue(first.idempotency_completed)
        self.assertEqual(first.idempotency_key, second.idempotency_key)
        self.assertTrue(second.idempotency_completed)
        self.assertEqual(second.data, {"issue_id": "KEY-1"})
        self.assertEqual(store.completed_count(), 1)

    def test_different_arguments_execute_separately(self):
        fake, store, gateway = self.make_gateway([mutating_tool()])

        gateway.execute(
            user_id="user-a",
            tool_id=MUTATING_TOOL,
            arguments={"summary": "one"},
        )
        gateway.execute(
            user_id="user-a",
            tool_id=MUTATING_TOOL,
            arguments={"summary": "two"},
        )

        self.assertEqual(len(fake.calls), 2)
        self.assertEqual(store.completed_count(), 2)

    def test_read_only_tool_bypasses_persistent_idempotency(self):
        fake, store, gateway = self.make_gateway([read_only_tool()])

        first = gateway.execute(
            user_id="user-a",
            tool_id=READ_ONLY_TOOL,
            arguments={"repo": "automa"},
        )
        second = gateway.execute(
            user_id="user-a",
            tool_id=READ_ONLY_TOOL,
            arguments={"repo": "automa"},
        )

        self.assertEqual(len(fake.calls), 2)
        self.assertEqual(store.completed_count(), 0)
        self.assertFalse(first.idempotency_completed)
        self.assertFalse(second.idempotency_completed)

    def test_failed_mutation_is_released_and_can_retry(self):
        fake, store, gateway = self.make_gateway(
            [mutating_tool()],
            script=[failure(), success()],
        )

        first = gateway.execute(
            user_id="user-a", tool_id=MUTATING_TOOL, arguments={"summary": "x"}
        )
        second = gateway.execute(
            user_id="user-a", tool_id=MUTATING_TOOL, arguments={"summary": "x"}
        )

        self.assertFalse(first.success)
        self.assertFalse(first.idempotency_completed)
        self.assertTrue(second.success)
        self.assertTrue(second.idempotency_completed)
        self.assertEqual(len(fake.calls), 2)
        self.assertEqual(store.completed_count(), 1)

    def test_in_progress_mutation_is_not_executed_twice(self):
        fake, store, gateway = self.make_gateway([mutating_tool()])
        key = build_idempotency_key(
            "session-1", "step-1", MUTATING_TOOL, {"summary": "x"}
        )
        store.begin(
            key,
            session_id="session-1",
            step_id="step-1",
            tool_name=MUTATING_TOOL,
            arguments_hash=arguments_hash({"summary": "x"}),
        )

        with self.assertRaises(IdempotencyInProgressError):
            gateway.execute(
                user_id="user-a",
                tool_id=MUTATING_TOOL,
                arguments={"summary": "x"},
            )

        self.assertEqual(fake.calls, [])


class DjangoIdempotencyStoreTests(TestCase):
    def test_completed_record_is_reused_without_raw_arguments_or_secrets(self):
        store = DjangoIdempotencyStore()
        arguments = {"summary": "Create it", "api_key": "SUPER_SECRET"}
        key = build_idempotency_key(
            "session-1", "step-1", MUTATING_TOOL, arguments
        )

        first = store.begin(
            key,
            session_id="session-1",
            step_id="step-1",
            tool_name=MUTATING_TOOL,
            arguments_hash=arguments_hash(arguments),
        )
        self.assertTrue(first.acquired)

        store.complete(
            key,
            success(data={"issue_id": "KEY-1", "api_key": "SUPER_SECRET"}),
        )
        record = IdempotencyRecord.objects.get(key=key)
        self.assertEqual(record.status, IdempotencyRecord.STATUS_COMPLETED)
        self.assertEqual(record.result_data["api_key"], "[REDACTED]")
        self.assertEqual(record.result_error, "")
        self.assertNotIn("SUPER_SECRET", str(record.result_data))
        self.assertNotIn("Create it", record.arguments_hash)

        second_store = DjangoIdempotencyStore()
        reused = second_store.begin(
            key,
            session_id="session-1",
            step_id="step-1",
            tool_name=MUTATING_TOOL,
            arguments_hash=arguments_hash(arguments),
        )

        self.assertIsNotNone(reused.completed)
        self.assertTrue(reused.completed.idempotency_completed)
        self.assertEqual(reused.completed.idempotency_key, key)
        self.assertEqual(reused.completed.data["issue_id"], "KEY-1")

    def test_django_gateway_reuses_completed_mutation(self):
        fake = FakeGateway(tools=[mutating_tool()])
        gateway = IdempotentToolGateway(
            fake,
            DjangoIdempotencyStore(),
            session_id="session-1",
            step_id="step-1",
        )
        gateway.list_tools(user_id="user-a", tool_slugs=[MUTATING_TOOL])

        first = gateway.execute(
            user_id="user-a",
            tool_id=MUTATING_TOOL,
            arguments={"summary": "Create it"},
        )
        second = gateway.execute(
            user_id="user-a",
            tool_id=MUTATING_TOOL,
            arguments={"summary": "Create it"},
        )

        self.assertEqual(len(fake.calls), 1)
        self.assertTrue(first.idempotency_completed)
        self.assertTrue(second.idempotency_completed)
        self.assertEqual(IdempotencyRecord.objects.count(), 1)

    def test_read_only_tool_creates_no_record(self):
        fake = FakeGateway(tools=[read_only_tool()])
        gateway = IdempotentToolGateway(
            fake,
            DjangoIdempotencyStore(),
            session_id="session-1",
            step_id="step-1",
        )
        gateway.list_tools(user_id="user-a", tool_slugs=[READ_ONLY_TOOL])

        gateway.execute(
            user_id="user-a", tool_id=READ_ONLY_TOOL, arguments={"repo": "x"}
        )

        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(IdempotencyRecord.objects.count(), 0)
