"""Deterministic task-level tool selection tests."""

from django.test import TestCase

from engine.models import (
    Agent,
    AgentToolPermission,
    AgentToolkit,
    ManagedTool,
    Toolkit,
)
from engine.services.tool_selection import (
    ToolSelectionError,
    ToolSelectionService,
    select_tools_for_task,
)


def make_toolkit(slug, name=None, domains=None, is_enabled=True):
    return Toolkit.objects.create(
        slug=slug,
        name=name or slug.title(),
        domains=domains or [],
        is_enabled=is_enabled,
    )


def make_tool(slug, toolkit, name=None, description="", is_enabled=True):
    return ManagedTool.objects.create(
        slug=slug,
        name=name or slug.replace("_", " ").title(),
        description=description,
        toolkit=toolkit,
        domains=list(toolkit.domains or []),
        is_enabled=is_enabled,
        is_mutating=True,
    )


def assign(agent, toolkit, priority=100):
    return AgentToolkit.objects.create(
        agent=agent, toolkit=toolkit, is_enabled=True, priority=priority
    )


def permit(agent, tool, is_enabled=True, is_default=False):
    return AgentToolPermission.objects.create(
        agent=agent,
        tool=tool,
        is_enabled=is_enabled,
        is_default=is_default,
    )


class ToolSelectionServiceTests(TestCase):
    def setUp(self):
        self.agent = Agent.objects.get(agent_id="it_agent")
        self.crm_agent = Agent.objects.get(agent_id="crm_agent")

        self.github = make_toolkit("github", "GitHub", ["it"])
        self.hubspot = make_toolkit("hubspot", "HubSpot", ["crm"])

        self.github_repo = make_tool(
            "GITHUB_GET_A_REPOSITORY",
            self.github,
            name="Get repository",
            description="Read repository metadata from GitHub",
        )
        self.github_issue = make_tool(
            "GITHUB_CREATE_AN_ISSUE",
            self.github,
            name="Create an issue",
            description="Create a GitHub issue",
        )
        self.hubspot_contact = make_tool(
            "HUBSPOT_CREATE_CONTACT",
            self.hubspot,
            name="Create a contact",
            description="Create a HubSpot contact",
        )

        assign(self.agent, self.github, priority=10)
        permit(self.agent, self.github_repo)
        permit(self.agent, self.github_issue)
        assign(self.crm_agent, self.hubspot, priority=10)
        permit(self.crm_agent, self.hubspot_contact)

        self.service = ToolSelectionService()

    def test_it_task_cannot_select_crm_only_tool(self):
        result = self.service.select_tools_for_task(
            "it_agent",
            "create a hubspot contact from github",
            requested_tool_ids=["HUBSPOT_CREATE_CONTACT"],
        )

        self.assertNotIn("HUBSPOT_CREATE_CONTACT", result.selected_tool_ids)
        self.assertIn("HUBSPOT_CREATE_CONTACT", result.unavailable_tool_ids)

    def test_crm_task_cannot_select_it_only_tool(self):
        result = select_tools_for_task(
            "crm_agent",
            "create a github issue for the hubspot contact",
            requested_tool_ids=["GITHUB_CREATE_AN_ISSUE"],
        )

        self.assertNotIn("GITHUB_CREATE_AN_ISSUE", result.selected_tool_ids)
        self.assertIn("GITHUB_CREATE_AN_ISSUE", result.unavailable_tool_ids)

    def test_disabled_tool_is_rejected(self):
        disabled = make_tool(
            "GITHUB_DELETE_A_REPOSITORY",
            self.github,
            name="Delete repository",
            is_enabled=False,
        )
        permit(self.agent, disabled)

        result = self.service.select_tools_for_task(
            "it_agent",
            "delete the repository",
            requested_tool_ids=[disabled.slug],
        )

        self.assertNotIn(disabled.slug, result.selected_tool_ids)
        self.assertEqual(result.unavailable_tool_ids, [disabled.slug])

    def test_tool_from_unassigned_toolkit_is_rejected(self):
        jira = make_toolkit("jira", "Jira", ["it"])
        jira_issue = make_tool(
            "JIRA_CREATE_ISSUE",
            jira,
            name="Create issue",
            description="Create a Jira issue",
        )
        permit(self.agent, jira_issue)

        result = self.service.select_tools_for_task(
            "it_agent",
            "create a jira issue",
            requested_tool_ids=[jira_issue.slug],
        )

        self.assertNotIn(jira_issue.slug, result.selected_tool_ids)
        self.assertEqual(result.unavailable_tool_ids, [jira_issue.slug])
        self.assertEqual(result.missing_toolkits, ["jira"])

    def test_explicit_enabled_requested_tool_is_selected_first(self):
        result = self.service.select_tools_for_task(
            "it_agent",
            "create a github issue",
            requested_tool_ids=[self.github_repo.slug],
            max_tools=1,
        )

        self.assertEqual(result.selected_tool_ids, [self.github_repo.slug])
        self.assertEqual(result.selected_toolkit_slugs, ["github"])

    def test_max_tools_is_respected(self):
        result = self.service.select_tools_for_task(
            "it_agent",
            "get repository and create issue",
            requested_tool_ids=[self.github_repo.slug, self.github_issue.slug],
            max_tools=1,
        )

        self.assertEqual(result.selected_tool_ids, [self.github_repo.slug])

    def test_task_text_selects_only_relevant_enabled_tools(self):
        result = self.service.select_tools_for_task(
            "it_agent",
            "read the github repository details",
            max_tools=12,
        )

        self.assertIn(self.github_repo.slug, result.selected_tool_ids)
        self.assertNotIn(self.hubspot_contact.slug, result.selected_tool_ids)
        self.assertIn("task_selection", result.selection_reason)

    def test_legacy_agent_tool_ids_fallback(self):
        legacy = Agent.objects.create(
            agent_id="legacy_agent",
            name="Legacy Agent",
            description="Old record",
            system_prompt="Legacy",
            tool_ids=["LEGACY_TOOL_A", "LEGACY_TOOL_B"],
        )

        result = self.service.select_tools_for_task(
            legacy.agent_id, "do the legacy thing", max_tools=1
        )

        self.assertEqual(result.selected_tool_ids, ["LEGACY_TOOL_A"])
        self.assertIn("legacy_fallback", result.selection_reason)

    def test_legacy_fallback_reports_unavailable_requested_tools(self):
        legacy = Agent.objects.create(
            agent_id="legacy_agent",
            name="Legacy Agent",
            description="Old record",
            system_prompt="Legacy",
            tool_ids=["LEGACY_TOOL_A"],
        )

        result = self.service.select_tools_for_task(
            legacy.agent_id,
            "anything",
            requested_tool_ids=["LEGACY_TOOL_A", "MISSING_TOOL"],
            max_tools=12,
        )

        self.assertEqual(result.selected_tool_ids, ["LEGACY_TOOL_A"])
        self.assertEqual(result.unavailable_tool_ids, ["MISSING_TOOL"])

    def test_default_permissions_are_selected_before_text_matches(self):
        AgentToolPermission.objects.filter(
            agent=self.agent, tool=self.github_repo
        ).update(is_default=True)

        result = self.service.select_tools_for_task(
            "it_agent", "unrelated zzz", max_tools=1
        )

        self.assertEqual(result.selected_tool_ids, [self.github_repo.slug])

    def test_invalid_inputs_raise_selection_error(self):
        with self.assertRaises(ToolSelectionError):
            self.service.select_tools_for_task("missing_agent", "do work")
        with self.assertRaises(ToolSelectionError):
            self.service.select_tools_for_task("it_agent", None)
        with self.assertRaises(ToolSelectionError):
            self.service.select_tools_for_task("it_agent", "work", max_tools=0)
        with self.assertRaises(ToolSelectionError):
            self.service.select_tools_for_task(
                "it_agent", "work", requested_tool_ids="TOOL"
            )
