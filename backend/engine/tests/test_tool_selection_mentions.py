from django.test import TestCase

from engine.models import (
    Agent,
    AgentToolPermission,
    AgentToolkit,
    ManagedTool,
    Toolkit,
)
from engine.services.tool_selection import ToolSelectionService


class ToolkitMentionSelectionTests(TestCase):
    def setUp(self):
        self.agent, _ = Agent.objects.get_or_create(
            agent_id="it_agent_mention_test",
            defaults={"name": "IT", "description": "it", "system_prompt": "it", "is_active": True},
        )
        for slug, name, tools in (
            ("github", "GitHub", ["GITHUB_LIST_REPOSITORIES_FOR_A_USER"]),
            ("jira", "Jira", ["JIRA_FIND_USERS", "JIRA_GET_ISSUE"]),
        ):
            toolkit = Toolkit.objects.create(
                slug=slug, name=name, is_enabled=True
            )
            AgentToolkit.objects.create(
                agent=self.agent, toolkit=toolkit, is_enabled=True
            )
            for tool_slug in tools:
                tool = ManagedTool.objects.create(
                    toolkit=toolkit,
                    slug=tool_slug,
                    name=tool_slug.replace("_", " ").title(),
                    description="find users repositories",
                    is_enabled=True,
                )
                AgentToolPermission.objects.create(
                    agent=self.agent, tool=tool, is_enabled=True
                )

    def test_named_app_limits_tools_to_that_app(self):
        result = ToolSelectionService().select_tools_for_task(
            self.agent.pk,
            "Find shamooon1 user's 5 most recently updated GitHub repos",
        )
        self.assertEqual(
            result.selected_tool_ids, ["GITHUB_LIST_REPOSITORIES_FOR_A_USER"]
        )

    def test_no_named_app_keeps_all_toolkits(self):
        result = ToolSelectionService().select_tools_for_task(
            self.agent.pk, "find users"
        )
        self.assertIn("JIRA_FIND_USERS", result.selected_tool_ids)
        self.assertIn(
            "GITHUB_LIST_REPOSITORIES_FOR_A_USER", result.selected_tool_ids
        )
