"""Tests for the idempotent toolkit domain seed command."""

from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from engine.models import Agent, AgentToolkit, Toolkit


EXPECTED_TOOLKITS = {
    "it_agent": {
        "github",
        "gitlab",
        "jira",
        "linear",
        "slack",
        "notion",
        "sentry",
        "datadog",
        "vercel",
        "cloudflare",
    },
    "crm_agent": {
        "hubspot",
        "salesforce",
        "pipedrive",
        "zoho_crm",
        "airtable",
        "googlesheets",
        "whatsapp",
    },
    "sales_agent": {
        "gmail",
        "outlook",
        "linkedin",
        "hubspot",
        "googlecalendar",
        "slack",
        "googlesheets",
    },
    "marketing_agent": {
        "linkedin",
        "canva",
        "mailchimp",
        "hubspot",
        "googleanalytics",
        "googleads",
        "meta_ads",
        "youtube",
        "slack",
    },
    "hr_agent": {
        "gmail",
        "outlook",
        "microsoft365",
        "googlecalendar",
        "googledrive",
        "googledocs",
        "notion",
    },
    "research_agent": {
        "web_search",
        "notion",
        "googledrive",
        "googledocs",
        "googlesheets",
    },
    "security_ops_agent": {
        "jira",
        "slack",
        "github",
        "sentry",
        "datadog",
        "cloudflare",
    },
}

EXPECTED_TOOLKIT_COUNT = 31
EXPECTED_LINK_COUNT = sum(len(slugs) for slugs in EXPECTED_TOOLKITS.values())


class SeedToolkitDomainsTests(TestCase):
    def run_seed(self):
        stdout = StringIO()
        call_command("seed_toolkit_domains", stdout=stdout)
        return stdout.getvalue()

    def test_seed_creates_agents_toolkits_and_links(self):
        self.run_seed()

        self.assertEqual(
            set(
                Agent.objects.filter(agent_id__in=EXPECTED_TOOLKITS).values_list(
                    "agent_id", flat=True
                )
            ),
            set(EXPECTED_TOOLKITS),
        )
        self.assertEqual(Toolkit.objects.count(), EXPECTED_TOOLKIT_COUNT)
        self.assertEqual(AgentToolkit.objects.count(), EXPECTED_LINK_COUNT)

    def test_seed_is_idempotent(self):
        self.run_seed()
        first_counts = (
            Agent.objects.count(),
            Toolkit.objects.count(),
            AgentToolkit.objects.count(),
        )

        output = self.run_seed()

        self.assertEqual(
            (
                Agent.objects.count(),
                Toolkit.objects.count(),
                AgentToolkit.objects.count(),
            ),
            first_counts,
        )
        self.assertIn("0 agents created", output)
        self.assertIn("0 toolkits created", output)
        self.assertIn("0 agent-toolkit links created", output)

    def test_each_agent_has_exactly_the_expected_toolkits(self):
        self.run_seed()

        for agent_id, expected_slugs in EXPECTED_TOOLKITS.items():
            actual = set(
                AgentToolkit.objects.filter(agent_id=agent_id).values_list(
                    "toolkit__slug", flat=True
                )
            )
            self.assertEqual(actual, expected_slugs, agent_id)

    def test_toolkit_domains_are_aggregated_across_agents(self):
        self.run_seed()

        self.assertEqual(
            Toolkit.objects.get(slug="github").domains, ["it", "security_ops"]
        )
        self.assertEqual(
            Toolkit.objects.get(slug="hubspot").domains, ["crm", "sales", "marketing"]
        )
        self.assertEqual(
            Toolkit.objects.get(slug="notion").domains, ["it", "hr", "research"]
        )

    def test_seed_priorities_follow_assignment_order(self):
        self.run_seed()

        links = list(
            AgentToolkit.objects.filter(agent_id="it_agent").order_by("priority")
        )
        self.assertEqual(
            [link.toolkit.slug for link in links],
            [
                "github",
                "gitlab",
                "jira",
                "linear",
                "slack",
                "notion",
                "sentry",
                "datadog",
                "vercel",
                "cloudflare",
            ],
        )
        self.assertEqual(
            [link.priority for link in links],
            [(index + 1) * 10 for index in range(len(links))],
        )

    def test_seed_reactivates_inactive_seeded_agent(self):
        Agent.objects.filter(agent_id="it_agent").update(is_active=False)

        self.run_seed()

        self.assertTrue(Agent.objects.get(agent_id="it_agent").is_active)

    def test_security_ops_has_only_defensive_administrative_toolkits(self):
        self.run_seed()

        self.assertEqual(
            EXPECTED_TOOLKITS["security_ops_agent"],
            {
                "jira",
                "slack",
                "github",
                "sentry",
                "datadog",
                "cloudflare",
            },
        )
