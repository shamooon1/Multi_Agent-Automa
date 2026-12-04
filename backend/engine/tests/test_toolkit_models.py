"""Model constraint and default tests for database-managed toolkits."""

from django.db import IntegrityError, transaction
from django.test import TestCase

from engine.models import (
    Agent,
    AgentToolPermission,
    AgentToolkit,
    ManagedTool,
    Toolkit,
)


def make_agent(agent_id="constraint_agent"):
    return Agent.objects.create(
        agent_id=agent_id,
        name="Constraint Agent",
        description="Used by toolkit model tests.",
        system_prompt="Test only.",
    )


class ToolkitModelTests(TestCase):
    def test_toolkit_defaults(self):
        toolkit = Toolkit.objects.create(slug="github", name="GitHub")

        self.assertEqual(toolkit.description, "")
        self.assertEqual(toolkit.domains, [])
        self.assertTrue(toolkit.is_enabled)
        self.assertEqual(toolkit.sync_status, Toolkit.SYNC_PENDING)
        self.assertIsNone(toolkit.last_synced_at)
        self.assertEqual(toolkit.tool_count, 0)

    def test_toolkit_slug_is_unique(self):
        Toolkit.objects.create(slug="github", name="GitHub")

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Toolkit.objects.create(slug="github", name="Duplicate GitHub")

    def test_managed_tool_defaults(self):
        toolkit = Toolkit.objects.create(slug="github", name="GitHub")
        tool = ManagedTool.objects.create(
            slug="GITHUB_CREATE_AN_ISSUE",
            name="Create an issue",
            toolkit=toolkit,
        )

        self.assertEqual(tool.input_schema, {})
        self.assertEqual(tool.output_schema, {})
        self.assertEqual(tool.domains, [])
        self.assertEqual(tool.risk_level, ManagedTool.RISK_MEDIUM)
        self.assertFalse(tool.is_enabled)
        self.assertTrue(tool.is_discoverable)
        self.assertFalse(tool.is_mutating)

    def test_managed_tool_slug_is_unique(self):
        toolkit = Toolkit.objects.create(slug="github", name="GitHub")
        ManagedTool.objects.create(
            slug="GITHUB_CREATE_AN_ISSUE",
            name="Create an issue",
            toolkit=toolkit,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ManagedTool.objects.create(
                    slug="GITHUB_CREATE_AN_ISSUE",
                    name="Duplicate issue tool",
                    toolkit=toolkit,
                )

    def test_agent_toolkit_is_unique_per_agent_and_toolkit(self):
        agent = make_agent()
        toolkit = Toolkit.objects.create(slug="github", name="GitHub")
        AgentToolkit.objects.create(agent=agent, toolkit=toolkit)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AgentToolkit.objects.create(agent=agent, toolkit=toolkit)

    def test_agent_tool_permission_is_unique_per_agent_and_tool(self):
        agent = make_agent()
        toolkit = Toolkit.objects.create(slug="github", name="GitHub")
        tool = ManagedTool.objects.create(
            slug="GITHUB_CREATE_AN_ISSUE",
            name="Create an issue",
            toolkit=toolkit,
        )
        AgentToolPermission.objects.create(agent=agent, tool=tool)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AgentToolPermission.objects.create(agent=agent, tool=tool)

    def test_related_names_are_available(self):
        agent = make_agent()
        toolkit = Toolkit.objects.create(slug="github", name="GitHub")
        tool = ManagedTool.objects.create(
            slug="GITHUB_CREATE_AN_ISSUE",
            name="Create an issue",
            toolkit=toolkit,
        )
        AgentToolkit.objects.create(agent=agent, toolkit=toolkit)
        AgentToolPermission.objects.create(agent=agent, tool=tool)

        self.assertEqual(list(agent.toolkit_links.all()), [agent.toolkit_links.get()])
        self.assertEqual(list(agent.tool_permissions.all()), [agent.tool_permissions.get()])
        self.assertEqual(list(toolkit.agent_links.all()), [toolkit.agent_links.get()])
        self.assertEqual(list(toolkit.tools.all()), [tool])
        self.assertEqual(list(tool.agent_permissions.all()), [tool.agent_permissions.get()])
