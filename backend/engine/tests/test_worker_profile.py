from django.test import TestCase

from engine.models import Agent
from engine.worker.profile import AgentProfileError, load_agent_profile


class AgentProfileTests(TestCase):
    def test_loads_active_seeded_agent(self):
        profile = load_agent_profile("it_agent")
        self.assertEqual(profile.agent_id, "it_agent")
        self.assertEqual(profile.name, "IT & Engineering Agent")
        self.assertIn("JIRA_CREATE_ISSUE", profile.tool_ids)
        self.assertIsInstance(profile.risk_overrides, dict)

    def test_unknown_agent_fails_closed(self):
        with self.assertRaises(AgentProfileError):
            load_agent_profile("does_not_exist")

    def test_inactive_agent_fails_closed(self):
        Agent.objects.filter(agent_id="it_agent").update(is_active=False)
        with self.assertRaises(AgentProfileError):
            load_agent_profile("it_agent")

    def test_missing_agent_id_fails_closed(self):
        with self.assertRaises(AgentProfileError):
            load_agent_profile("")
