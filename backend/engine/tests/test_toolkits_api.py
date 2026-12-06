"""Authenticated API tests for managed toolkits and tools."""

from unittest.mock import patch

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from engine.models import (
    Agent,
    AgentToolPermission,
    AgentToolkit,
    ManagedTool,
    Toolkit,
)
from engine.services.toolkit_catalog import (
    resolve_agent_allowed_tool_ids,
    upsert_managed_tool,
    upsert_toolkit,
)
from engine.services.toolkit_sync import ToolkitSyncService


TOKEN = "test-token"
TOOLKITS_URL = "/api/engine/toolkits/"
SYNC_URL = "/api/engine/toolkits/sync/"
TOOLS_URL = "/api/engine/tools/"
AGENT_TOOLKITS_URL = "/api/engine/agents/it_agent/toolkits/"
AGENT_TOOLS_URL = "/api/engine/agents/it_agent/tools/"


def auth_headers(user_id="user-a", token=TOKEN):
    return {
        "HTTP_X_ENGINE_TOKEN": token,
        "HTTP_X_ENGINE_USER_ID": user_id,
    }


class FakeProvider:
    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error
        self.calls = []

    def fetch_toolkit(self, slug):
        self.calls.append(slug)
        if self.error is not None:
            raise self.error
        return self.payload


@override_settings(ENGINE_INTERNAL_TOKEN=TOKEN, DEBUG=False)
class ToolkitApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.agent, _ = Agent.objects.get_or_create(
            agent_id="it_agent",
            defaults={
                "name": "IT & Engineering Agent",
                "description": "Handles engineering tasks",
                "system_prompt": "Be concise",
            },
        )
        self.github = upsert_toolkit(
            "github",
            name="GitHub",
            description="Source control",
            domains=["it"],
        )
        self.jira = upsert_toolkit(
            "jira",
            name="Jira",
            domains=["it", "crm"],
            is_enabled=False,
        )
        self.github_issue = upsert_managed_tool(
            "GITHUB_CREATE_AN_ISSUE",
            self.github,
            name="Create an issue",
            is_enabled=True,
            risk_level="high",
            is_mutating=True,
        )
        self.github_repo = upsert_managed_tool(
            "GITHUB_GET_A_REPOSITORY",
            self.github,
            name="Get repository",
            is_enabled=True,
        )
        self.jira_issue = upsert_managed_tool(
            "JIRA_CREATE_ISSUE",
            self.jira,
            name="Create Jira issue",
            is_enabled=True,
        )
        AgentToolkit.objects.update_or_create(
            agent=self.agent,
            toolkit=self.github,
            defaults={"is_enabled": True, "priority": 10},
        )

    def test_unauthenticated_requests_fail(self):
        responses = [
            self.client.get(TOOLKITS_URL),
            self.client.get(TOOLS_URL),
            self.client.post(SYNC_URL, {"toolkit_slugs": ["github"]}, format="json"),
            self.client.get(AGENT_TOOLKITS_URL),
            self.client.post(AGENT_TOOLS_URL, {}, format="json"),
        ]

        for response in responses:
            self.assertIn(response.status_code, (401, 403))

    def test_toolkit_list_filters(self):
        response = self.client.get(TOOLKITS_URL, **auth_headers())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 2)

        by_domain = self.client.get(
            f"{TOOLKITS_URL}?domain=it", **auth_headers()
        )
        self.assertEqual(
            {row["slug"] for row in by_domain.data["toolkits"]},
            {"github", "jira"},
        )

        enabled = self.client.get(
            f"{TOOLKITS_URL}?enabled=false", **auth_headers()
        )
        self.assertEqual(
            [row["slug"] for row in enabled.data["toolkits"]], ["jira"]
        )

        by_agent = self.client.get(
            f"{TOOLKITS_URL}?agent_id=it_agent", **auth_headers()
        )
        self.assertEqual(
            [row["slug"] for row in by_agent.data["toolkits"]], ["github"]
        )

    def test_tool_list_filters_and_agent_permissions(self):
        response = self.client.get(
            f"{TOOLS_URL}?toolkit=github", **auth_headers()
        )
        self.assertEqual(response.data["count"], 2)

        enabled = self.client.get(
            f"{TOOLS_URL}?enabled=true", **auth_headers()
        )
        self.assertEqual(enabled.data["count"], 3)

        by_domain = self.client.get(
            f"{TOOLS_URL}?domain=crm", **auth_headers()
        )
        self.assertEqual(
            [row["slug"] for row in by_domain.data["tools"]],
            ["JIRA_CREATE_ISSUE"],
        )

        without_permissions = self.client.get(
            f"{TOOLS_URL}?agent_id=it_agent", **auth_headers()
        )
        self.assertFalse(
            any(row["allowed"] for row in without_permissions.data["tools"])
        )

        AgentToolPermission.objects.create(
            agent=self.agent, tool=self.github_issue, is_enabled=True
        )
        AgentToolPermission.objects.create(
            agent=self.agent, tool=self.github_repo, is_enabled=True
        )
        by_agent = self.client.get(
            f"{TOOLS_URL}?agent_id=it_agent", **auth_headers()
        )
        self.assertEqual(
            {row["slug"] for row in by_agent.data["tools"]},
            {"GITHUB_CREATE_AN_ISSUE", "GITHUB_GET_A_REPOSITORY"},
        )
        self.assertTrue(all(row["allowed"] for row in by_agent.data["tools"]))

    def test_patch_tool_updates_policy_fields(self):
        response = self.client.patch(
            f"{TOOLS_URL}GITHUB_CREATE_AN_ISSUE/",
            {
                "enabled": False,
                "domains": ["it", "security_ops"],
                "risk_level": "medium",
            },
            format="json",
            **auth_headers(),
        )

        self.assertEqual(response.status_code, 200)
        self.github_issue.refresh_from_db()
        self.assertFalse(self.github_issue.is_enabled)
        self.assertEqual(self.github_issue.domains, ["it", "security_ops"])
        self.assertEqual(self.github_issue.risk_level, "medium")

    def test_invalid_agent_tool_and_patch_inputs_are_rejected(self):
        missing_agent = self.client.get(
            "/api/engine/agents/missing/toolkits/", **auth_headers()
        )
        self.assertEqual(missing_agent.status_code, 404)

        missing_tool = self.client.post(
            AGENT_TOOLS_URL,
            {"tool_slug": "MISSING_TOOL", "enabled": True},
            format="json",
            **auth_headers(),
        )
        self.assertEqual(missing_tool.status_code, 404)

        missing_patch = self.client.patch(
            f"{TOOLS_URL}MISSING_TOOL/",
            {"enabled": True},
            format="json",
            **auth_headers(),
        )
        self.assertEqual(missing_patch.status_code, 404)

        bad_risk = self.client.patch(
            f"{TOOLS_URL}GITHUB_CREATE_AN_ISSUE/",
            {"risk_level": "critical"},
            format="json",
            **auth_headers(),
        )
        self.assertEqual(bad_risk.status_code, 400)

        bad_bool = self.client.get(
            f"{TOOLKITS_URL}?enabled=maybe", **auth_headers()
        )
        self.assertEqual(bad_bool.status_code, 400)

    def test_sync_failure_is_returned_and_recorded(self):
        service = ToolkitSyncService(
            provider=FakeProvider(error=RuntimeError("Composio down"))
        )
        with patch("engine.api.toolkits.toolkit_sync_service", service):
            response = self.client.post(
                SYNC_URL,
                {"toolkit_slugs": ["gitlab"]},
                format="json",
                **auth_headers(),
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"][0]["status"], "failed")
        self.assertEqual(
            response.data["results"][0]["error"], "toolkit_sync_failed"
        )
        self.assertNotIn("Composio down", str(response.data))
        self.assertEqual(
            Toolkit.objects.get(slug="gitlab").sync_status,
            Toolkit.SYNC_FAILED,
        )

    def test_sync_import_does_not_enable_tools(self):
        service = ToolkitSyncService(
            provider=FakeProvider(
                {
                    "name": "Linear",
                    "description": "Issue tracking",
                    "domains": ["it"],
                    "tools": [
                        {
                            "slug": "LINEAR_CREATE_ISSUE",
                            "name": "Create issue",
                            "is_enabled": True,
                        }
                    ],
                }
            )
        )
        with patch("engine.api.toolkits.toolkit_sync_service", service):
            response = self.client.post(
                SYNC_URL,
                {"toolkit_slugs": ["linear"]},
                format="json",
                **auth_headers(),
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"][0]["status"], "synced")
        tool = ManagedTool.objects.get(slug="LINEAR_CREATE_ISSUE")
        self.assertFalse(tool.is_enabled)

    def test_agent_toolkit_assignment_and_unassignment(self):
        listed = self.client.get(AGENT_TOOLKITS_URL, **auth_headers())
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.data["toolkits"][0]["slug"], "github")
        self.assertEqual(listed.data["toolkits"][0]["enabled_tool_count"], 2)

        assigned = self.client.post(
            AGENT_TOOLKITS_URL,
            {"toolkit_slug": "jira", "assigned": True, "priority": 20},
            format="json",
            **auth_headers(),
        )
        self.assertEqual(assigned.status_code, 201)
        self.assertTrue(
            AgentToolkit.objects.filter(
                agent=self.agent, toolkit=self.jira, is_enabled=True
            ).exists()
        )

        removed = self.client.post(
            AGENT_TOOLKITS_URL,
            {"toolkit_slug": "jira", "assigned": False},
            format="json",
            **auth_headers(),
        )
        self.assertEqual(removed.status_code, 200)
        self.assertTrue(removed.data["removed"])
        self.assertFalse(
            AgentToolkit.objects.filter(
                agent=self.agent, toolkit=self.jira
            ).exists()
        )

    def test_tool_permission_enable_and_disable_controls_allowed_ids(self):
        disabled = self.client.post(
            AGENT_TOOLS_URL,
            {"tool_slug": "GITHUB_GET_A_REPOSITORY", "enabled": False},
            format="json",
            **auth_headers(),
        )
        self.assertEqual(disabled.status_code, 201)
        self.assertNotIn(
            "GITHUB_GET_A_REPOSITORY",
            resolve_agent_allowed_tool_ids(self.agent.agent_id),
        )

        enabled = self.client.post(
            AGENT_TOOLS_URL,
            {"tool_slug": "GITHUB_GET_A_REPOSITORY", "enabled": True},
            format="json",
            **auth_headers(),
        )
        self.assertEqual(enabled.status_code, 200)
        self.assertIn(
            "GITHUB_GET_A_REPOSITORY",
            resolve_agent_allowed_tool_ids(self.agent.agent_id),
        )

        permission = AgentToolPermission.objects.get(
            agent=self.agent, tool=self.github_repo
        )
        self.assertTrue(permission.is_enabled)

        agent_tools = self.client.get(
            f"{TOOLS_URL}?agent_id=it_agent", **auth_headers()
        )
        get_repo = next(
            row
            for row in agent_tools.data["tools"]
            if row["slug"] == "GITHUB_GET_A_REPOSITORY"
        )
        self.assertTrue(get_repo["allowed"])

    def test_tool_permission_requires_assigned_toolkit(self):
        response = self.client.post(
            AGENT_TOOLS_URL,
            {"tool_slug": "JIRA_CREATE_ISSUE", "enabled": True},
            format="json",
            **auth_headers(),
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("not assigned", response.data["detail"])

    def test_unknown_toolkit_assignment_is_rejected(self):
        response = self.client.post(
            AGENT_TOOLKITS_URL,
            {"toolkit_slug": "missing", "assigned": True},
            format="json",
            **auth_headers(),
        )

        self.assertEqual(response.status_code, 404)
