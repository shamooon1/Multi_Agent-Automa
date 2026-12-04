"""Service tests for the database-managed toolkit catalog."""

from django.test import TestCase

from engine.models import (
    Agent,
    AgentToolPermission,
    AgentToolkit,
    ManagedTool,
    Toolkit,
)
from engine.services.toolkit_catalog import (
    list_agent_toolkits,
    list_agent_tools,
    refresh_tool_count,
    resolve_agent_allowed_tool_ids,
    upsert_managed_tool,
    upsert_toolkit,
)


class ToolkitCatalogTests(TestCase):
    def make_agent(self, agent_id="catalog_agent"):
        return Agent.objects.create(
            agent_id=agent_id,
            name="Catalog Agent",
            description="Service tests.",
            system_prompt="Test only.",
        )

    def test_upsert_toolkit_does_not_duplicate_records(self):
        first = upsert_toolkit(
            "github",
            name="GitHub",
            domains=["it"],
            description="Source control",
        )
        second = upsert_toolkit(
            "github",
            name="GitHub Enterprise",
            domains=["it", "security_ops"],
        )

        self.assertEqual(Toolkit.objects.filter(slug="github").count(), 1)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(second.name, "GitHub Enterprise")
        self.assertEqual(second.domains, ["it", "security_ops"])
        self.assertEqual(second.description, "Source control")

    def test_upsert_managed_tool_does_not_duplicate_or_enable(self):
        toolkit = upsert_toolkit("github", name="GitHub")
        first = upsert_managed_tool(
            "GITHUB_CREATE_AN_ISSUE",
            toolkit,
            name="Create an issue",
            risk_level="high",
        )
        second = upsert_managed_tool(
            "GITHUB_CREATE_AN_ISSUE",
            toolkit,
            description="Creates an issue",
        )

        self.assertEqual(
            ManagedTool.objects.filter(slug="GITHUB_CREATE_AN_ISSUE").count(),
            1,
        )
        self.assertEqual(first.pk, second.pk)
        self.assertFalse(second.is_enabled)
        self.assertEqual(second.risk_level, "high")
        self.assertEqual(second.description, "Creates an issue")
        self.assertEqual(second.domains, toolkit.domains)

    def test_upsert_managed_tool_preserves_existing_enablement(self):
        toolkit = upsert_toolkit("github", name="GitHub")
        tool = upsert_managed_tool("GITHUB_CREATE_AN_ISSUE", toolkit)
        tool.is_enabled = True
        tool.save(update_fields=["is_enabled"])

        upsert_managed_tool(
            "GITHUB_CREATE_AN_ISSUE",
            toolkit,
            description="Updated description",
        )

        tool.refresh_from_db()
        self.assertTrue(tool.is_enabled)
        self.assertEqual(tool.description, "Updated description")

    def test_refresh_tool_count(self):
        toolkit = upsert_toolkit("github", name="GitHub")
        upsert_managed_tool("GITHUB_CREATE_AN_ISSUE", toolkit)
        upsert_managed_tool("GITHUB_GET_A_REPOSITORY", toolkit)

        count = refresh_tool_count(toolkit.pk)

        toolkit.refresh_from_db()
        self.assertEqual(count, 2)
        self.assertEqual(toolkit.tool_count, 2)

    def test_agent_toolkit_listing_includes_enabled_tool_counts(self):
        agent = self.make_agent()
        github = upsert_toolkit("github", name="GitHub", domains=["it"])
        jira = upsert_toolkit("jira", name="Jira", domains=["it"])
        upsert_managed_tool("GITHUB_CREATE_AN_ISSUE", github, is_enabled=True)
        upsert_managed_tool("GITHUB_GET_A_REPOSITORY", github, is_enabled=False)
        upsert_managed_tool("JIRA_CREATE_ISSUE", jira, is_enabled=True)
        AgentToolkit.objects.create(agent=agent, toolkit=github, priority=10)
        AgentToolkit.objects.create(
            agent=agent, toolkit=jira, priority=20, is_enabled=False
        )

        rows = list(list_agent_toolkits(agent.agent_id))

        self.assertEqual([row.slug for row in rows], ["github", "jira"])
        self.assertEqual(rows[0].enabled_tool_count, 1)
        self.assertEqual(rows[0].assigned_tool_count, 2)
        self.assertEqual(rows[1].assignment_enabled, False)

    def test_effective_agent_tools_respect_toolkit_tool_and_permission_state(self):
        agent = self.make_agent()
        github = upsert_toolkit("github", name="GitHub")
        jira = upsert_toolkit("jira", name="Jira")
        allowed = upsert_managed_tool(
            "GITHUB_CREATE_AN_ISSUE", github, is_enabled=True
        )
        disabled_by_permission = upsert_managed_tool(
            "GITHUB_GET_A_REPOSITORY", github, is_enabled=True
        )
        globally_disabled = upsert_managed_tool(
            "GITHUB_LIST_REPOSITORIES_FOR_THE_AUTHENTICATED_USER",
            github,
            is_enabled=False,
        )
        unpermitted = upsert_managed_tool(
            "GITHUB_GET_A_REPOSITORY", github, is_enabled=True
        )
        unassigned_toolkit_tool = upsert_managed_tool(
            "JIRA_CREATE_ISSUE", jira, is_enabled=True
        )
        AgentToolkit.objects.create(agent=agent, toolkit=github)
        AgentToolPermission.objects.create(
            agent=agent,
            tool=allowed,
            is_enabled=True,
        )
        AgentToolPermission.objects.create(
            agent=agent,
            tool=disabled_by_permission,
            is_enabled=False,
        )
        AgentToolPermission.objects.create(
            agent=agent,
            tool=globally_disabled,
            is_enabled=True,
        )

        all_tools = set(
            list_agent_tools(agent.agent_id, enabled_only=False).values_list(
                "slug", flat=True
            )
        )
        allowed_tools = set(
            list_agent_tools(agent.agent_id, enabled_only=True).values_list(
                "slug", flat=True
            )
        )
        resolved = resolve_agent_allowed_tool_ids(agent.agent_id)

        self.assertEqual(
            all_tools,
            {
                allowed.slug,
                disabled_by_permission.slug,
                globally_disabled.slug,
                unpermitted.slug,
            },
        )
        self.assertEqual(allowed_tools, {allowed.slug})
        self.assertEqual(resolved, [allowed.slug])
        self.assertNotIn(unassigned_toolkit_tool.slug, all_tools)
