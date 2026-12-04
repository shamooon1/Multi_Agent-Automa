"""Worker integration tests for deterministic tool selection."""

from django.test import TestCase

from engine.gateway.fakes import FakeGateway
from engine.gateway.registry import ToolDefinition
from engine.models import (
    Agent,
    AgentToolPermission,
    AgentToolkit,
    ManagedTool,
    Toolkit,
)
from engine.tests.fakes import FakeDecisionLLM, finalize, make_step, tool_call
from engine.worker.subgraph import run_worker_step


JIRA_TOOL = "JIRA_CREATE_ISSUE"
GMAIL_TOOL = "GMAIL_SEND_EMAIL"


def definition(tool_id, toolkit):
    return ToolDefinition(
        tool_id=tool_id,
        toolkit=toolkit,
        name=tool_id.replace("_", " ").title(),
        description=f"{toolkit} tool",
        input_schema={"type": "object", "properties": {}},
    )


class RecordingGateway(FakeGateway):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.listed_slugs = []

    def list_tools(self, user_id, tool_slugs=None):
        self.listed_slugs.append(
            None if tool_slugs is None else list(tool_slugs)
        )
        return super().list_tools(user_id, tool_slugs)


class LeakyGateway(RecordingGateway):
    """Simulates a provider that ignores the requested slug filter."""

    def list_tools(self, user_id, tool_slugs=None):
        self.listed_slugs.append(
            None if tool_slugs is None else list(tool_slugs)
        )
        return list(self.tools)


class WorkerToolSelectionTests(TestCase):
    def setUp(self):
        self.agent = Agent.objects.get(agent_id="it_agent")
        jira = Toolkit.objects.create(slug="jira", name="Jira", domains=["it"])
        gmail = Toolkit.objects.create(
            slug="gmail", name="Gmail", domains=["hr"]
        )
        jira_row = ManagedTool.objects.create(
            slug=JIRA_TOOL,
            name="Create issue",
            description="Create a Jira issue",
            toolkit=jira,
            domains=["it"],
            is_enabled=True,
        )
        gmail_row = ManagedTool.objects.create(
            slug=GMAIL_TOOL,
            name="Send email",
            description="Send an email through Gmail",
            toolkit=gmail,
            domains=["hr"],
            is_enabled=True,
        )
        AgentToolkit.objects.create(agent=self.agent, toolkit=jira, priority=10)
        AgentToolkit.objects.create(agent=self.agent, toolkit=gmail, priority=20)
        AgentToolPermission.objects.create(
            agent=self.agent, tool=jira_row, is_enabled=True
        )
        AgentToolPermission.objects.create(
            agent=self.agent, tool=gmail_row, is_enabled=True
        )

        self.gateway = RecordingGateway(
            tools=[
                definition(JIRA_TOOL, "jira"),
                definition(GMAIL_TOOL, "gmail"),
            ]
        )

    def test_worker_loads_only_step_selected_tools(self):
        llm = FakeDecisionLLM([tool_call(JIRA_TOOL, {})])
        step = make_step(
            instruction="Create a Jira issue",
            selected_tool_ids=[JIRA_TOOL],
            selected_toolkit_slugs=["jira"],
        )

        result = run_worker_step(
            step=step, user_id="user-a", gateway=self.gateway, llm=llm
        )

        self.assertEqual(result.status, "success")
        self.assertEqual(result.selected_tool_ids, [JIRA_TOOL])
        self.assertEqual(result.selected_toolkit_slugs, ["jira"])
        self.assertEqual(self.gateway.listed_slugs, [[JIRA_TOOL]])
        payload = "\n".join(message.content for message in llm.calls[0])
        self.assertIn(JIRA_TOOL, payload)
        self.assertNotIn(GMAIL_TOOL, payload)

    def test_worker_auto_selects_but_does_not_load_every_permitted_tool(self):
        llm = FakeDecisionLLM([tool_call(JIRA_TOOL, {})])
        step = make_step(instruction="Create a Jira issue for the login bug")

        result = run_worker_step(
            step=step, user_id="user-a", gateway=self.gateway, llm=llm
        )

        self.assertEqual(result.status, "success")
        self.assertEqual(result.selected_tool_ids, [JIRA_TOOL])
        self.assertEqual(self.gateway.listed_slugs, [[JIRA_TOOL]])
        payload = "\n".join(message.content for message in llm.calls[0])
        self.assertIn(JIRA_TOOL, payload)
        self.assertNotIn(GMAIL_TOOL, payload)

    def test_worker_filters_out_tools_the_provider_returns_unrequested(self):
        gateway = LeakyGateway(
            tools=[
                definition(JIRA_TOOL, "jira"),
                definition(GMAIL_TOOL, "gmail"),
            ]
        )
        llm = FakeDecisionLLM([tool_call(JIRA_TOOL, {})])
        step = make_step(
            instruction="Create a Jira issue",
            selected_tool_ids=[JIRA_TOOL],
        )

        result = run_worker_step(
            step=step, user_id="user-a", gateway=gateway, llm=llm
        )

        self.assertEqual(result.status, "success")
        payload = "\n".join(message.content for message in llm.calls[0])
        self.assertIn(JIRA_TOOL, payload)
        self.assertNotIn(GMAIL_TOOL, payload)

    def test_empty_selection_does_not_load_all_agent_tools(self):
        llm = FakeDecisionLLM([finalize("Nothing to do")])
        step = make_step(instruction="zzz unrelated")

        result = run_worker_step(
            step=step, user_id="user-a", gateway=self.gateway, llm=llm
        )

        self.assertEqual(result.status, "success")
        self.assertEqual(result.selected_tool_ids, [])
        self.assertEqual(self.gateway.listed_slugs, [])
        self.assertEqual(self.gateway.listed_users, [])
