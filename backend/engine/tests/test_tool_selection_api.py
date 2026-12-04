"""Authenticated API tests for deterministic tool selection."""

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from engine.models import (
    Agent,
    AgentToolPermission,
    AgentToolkit,
    ManagedTool,
    Toolkit,
)


TOKEN = "test-token"
SELECTION_URL = "/api/engine/tool-selection/"


def auth_headers(user_id="user-a", token=TOKEN):
    return {
        "HTTP_X_ENGINE_TOKEN": token,
        "HTTP_X_ENGINE_USER_ID": user_id,
    }


@override_settings(ENGINE_INTERNAL_TOKEN=TOKEN, DEBUG=False)
class ToolSelectionApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.agent = Agent.objects.get(agent_id="it_agent")
        self.crm_agent = Agent.objects.get(agent_id="crm_agent")

        self.github = Toolkit.objects.create(
            slug="github", name="GitHub", domains=["it"]
        )
        self.hubspot = Toolkit.objects.create(
            slug="hubspot", name="HubSpot", domains=["crm"]
        )
        self.github_repo = ManagedTool.objects.create(
            slug="GITHUB_GET_A_REPOSITORY",
            name="Get repository",
            description="Read repository metadata",
            toolkit=self.github,
            domains=["it"],
            is_enabled=True,
        )
        self.crm_contact = ManagedTool.objects.create(
            slug="HUBSPOT_CREATE_CONTACT",
            name="Create contact",
            description="Create a HubSpot contact",
            toolkit=self.hubspot,
            domains=["crm"],
            is_enabled=True,
        )
        AgentToolkit.objects.create(agent=self.agent, toolkit=self.github)
        AgentToolPermission.objects.create(
            agent=self.agent, tool=self.github_repo, is_enabled=True
        )
        AgentToolkit.objects.create(agent=self.crm_agent, toolkit=self.hubspot)
        AgentToolPermission.objects.create(
            agent=self.crm_agent, tool=self.crm_contact, is_enabled=True
        )

    def post(self, payload, **overrides):
        headers = auth_headers()
        headers.update(overrides)
        return self.client.post(
            SELECTION_URL, payload, format="json", **headers
        )

    def test_unauthenticated_request_fails(self):
        response = self.client.post(
            SELECTION_URL,
            {"agent_id": "it_agent", "task_text": "read the github repository"},
            format="json",
        )
        self.assertIn(response.status_code, (401, 403))

    def test_selection_returns_scoped_tools(self):
        response = self.post(
            {
                "agent_id": "it_agent",
                "task_text": "read the github repository",
                "requested_tool_ids": ["GITHUB_GET_A_REPOSITORY"],
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            set(response.data),
            {
                "agent_id",
                "selected_toolkit_slugs",
                "selected_tool_ids",
                "unavailable_tool_ids",
                "missing_toolkits",
                "selection_reason",
            },
        )
        self.assertEqual(response.data["selected_tool_ids"][0], "GITHUB_GET_A_REPOSITORY")
        self.assertNotIn("HUBSPOT_CREATE_CONTACT", response.data["selected_tool_ids"])
        self.assertEqual(response.data["selected_toolkit_slugs"], ["github"])

    def test_unavailable_requested_tool_is_reported(self):
        response = self.post(
            {
                "agent_id": "it_agent",
                "task_text": "create a hubspot contact",
                "requested_tool_ids": ["HUBSPOT_CREATE_CONTACT"],
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["unavailable_tool_ids"], ["HUBSPOT_CREATE_CONTACT"]
        )
        self.assertNotIn("HUBSPOT_CREATE_CONTACT", response.data["selected_tool_ids"])

    def test_missing_task_text_is_rejected(self):
        response = self.post({"agent_id": "it_agent"})
        self.assertEqual(response.status_code, 400)

    def test_unknown_or_inactive_agent_is_rejected(self):
        missing = self.post(
            {"agent_id": "missing_agent", "task_text": "read the repository"}
        )
        self.assertEqual(missing.status_code, 404)

        Agent.objects.filter(agent_id="it_agent").update(is_active=False)
        inactive = self.post(
            {"agent_id": "it_agent", "task_text": "read the repository"}
        )
        self.assertEqual(inactive.status_code, 404)

    def test_invalid_max_tools_is_rejected(self):
        response = self.post(
            {
                "agent_id": "it_agent",
                "task_text": "read the repository",
                "max_tools": 0,
            }
        )
        self.assertEqual(response.status_code, 400)
