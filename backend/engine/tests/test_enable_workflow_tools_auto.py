from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from engine.models import Agent, AgentToolkit, AgentToolPermission, ManagedTool, Toolkit


class AutoGrantTests(TestCase):
    def setUp(self):
        self.agent, _ = Agent.objects.get_or_create(
            agent_id="research_agent", defaults={"name": "Research", "is_active": True}
        )
        self.docs = Toolkit.objects.create(
            slug="googledocs_t", name="Docs", sync_status=Toolkit.SYNC_SYNCED
        )
        self.pending = Toolkit.objects.create(
            slug="googlesheets_t", name="Sheets", sync_status=Toolkit.SYNC_PENDING
        )
        for toolkit in (self.docs, self.pending):
            AgentToolkit.objects.create(agent=self.agent, toolkit=toolkit)
        for slug in ("GDOCS_CREATE_DOCUMENT", "GDOCS_GET_DOCUMENT", "GDOCS_DELETE_DOCUMENT"):
            ManagedTool.objects.create(slug=slug, name=slug, toolkit=self.docs)

    def test_auto_grants_safe_tools_only_for_synced_toolkits(self):
        call_command("enable_workflow_tools", "--auto", "--agent", "research_agent", stdout=StringIO())
        granted = set(
            AgentToolPermission.objects.filter(agent=self.agent, is_enabled=True).values_list(
                "tool__slug", flat=True
            )
        )
        self.assertEqual(granted, {"GDOCS_CREATE_DOCUMENT", "GDOCS_GET_DOCUMENT"})
        self.assertTrue(ManagedTool.objects.get(slug="GDOCS_CREATE_DOCUMENT").is_enabled)
        self.assertFalse(ManagedTool.objects.get(slug="GDOCS_DELETE_DOCUMENT").is_enabled)

    def test_auto_does_not_touch_toolkits_that_already_have_grants(self):
        tool = ManagedTool.objects.get(slug="GDOCS_GET_DOCUMENT")
        AgentToolPermission.objects.create(agent=self.agent, tool=tool, is_enabled=True)
        call_command("enable_workflow_tools", "--auto", "--agent", "research_agent", stdout=StringIO())
        self.assertEqual(AgentToolPermission.objects.filter(agent=self.agent).count(), 1)


from django.test import override_settings
from rest_framework.test import APIClient


@override_settings(ENGINE_INTERNAL_TOKEN="test-token", DEBUG=False)
class AutoGrantApiTests(TestCase):
    def test_auto_grant_endpoint_grants_safe_tools(self):
        agent, _ = Agent.objects.get_or_create(
            agent_id="commerce_agent", defaults={"name": "Commerce", "is_active": True}
        )
        stripe = Toolkit.objects.create(slug="stripe_t", name="Stripe", sync_status=Toolkit.SYNC_SYNCED)
        AgentToolkit.objects.create(agent=agent, toolkit=stripe)
        for slug in ("STRIPE_LIST_CUSTOMERS", "STRIPE_CREATE_REFUND", "STRIPE_CREATE_PAYOUT"):
            ManagedTool.objects.create(slug=slug, name=slug, toolkit=stripe)

        client = APIClient()
        self.assertIn(client.post("/api/engine/toolkits/auto-grant/").status_code, (401, 403))
        response = client.post(
            "/api/engine/toolkits/auto-grant/",
            HTTP_X_ENGINE_TOKEN="test-token",
            HTTP_X_ENGINE_USER_ID="u",
        )
        self.assertEqual(response.status_code, 200)
        granted = set(
            AgentToolPermission.objects.filter(agent=agent).values_list("tool__slug", flat=True)
        )
        self.assertEqual(granted, {"STRIPE_LIST_CUSTOMERS"})
