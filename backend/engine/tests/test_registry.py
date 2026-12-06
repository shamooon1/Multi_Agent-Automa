"""Database-backed agent roster and seed migration tests."""

from django.test import TestCase

from engine.models import Agent
from engine.registry.agents import get_active_roster

EXPECTED_AGENTS = {
    "it_agent",
    "hr_agent",
    "sales_agent",
    "crm_agent",
    "knowledge_agent",
    "utility_agent",
    "browser_agent",  # added by migration 0005
}


class AgentRegistryTests(TestCase):
    def test_seed_migration_created_all_agents(self):
        seeded = set(Agent.objects.values_list("agent_id", flat=True))
        self.assertTrue(EXPECTED_AGENTS.issubset(seeded))

    def test_get_active_roster_returns_only_safe_fields(self):
        roster = get_active_roster()
        self.assertEqual(EXPECTED_AGENTS, {agent.agent_id for agent in roster})
        self.assertEqual(
            [agent.agent_id for agent in roster], sorted(EXPECTED_AGENTS)
        )
        for agent in roster:
            self.assertEqual(
                set(agent.model_dump()), {"agent_id", "name", "description", "toolkits"}
            )

    def test_inactive_agents_are_excluded(self):
        Agent.objects.filter(agent_id="utility_agent").update(is_active=False)
        self.assertNotIn("utility_agent", [a.agent_id for a in get_active_roster()])
