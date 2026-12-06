"""Tests for the idempotent toolkit domain seed command."""

from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from engine.models import Agent, AgentToolkit, Toolkit


# One owner per app: no app appears under two agents.
EXPECTED_TOOLKITS = {
    "it_agent": {
        "github", "gitlab", "bitbucket", "jira", "linear", "sentry",
        "vercel", "supabase", "posthog",
    },
    "security_ops_agent": {
        "datadog", "cloudflare", "pagerduty", "snyk", "servicenow",
        "freshservice", "jumpcloud",
    },
    "hr_agent": {"gmail", "outlook", "microsoft365", "slack"},
    "communication_agent": {"whatsapp", "agentphone", "dialpad"},
    "productivity_agent": {
        "notion", "googlecalendar", "googletasks", "todoist", "trello",
        "asana", "clickup", "monday", "calendly", "zoom",
    },
    "content_agent": {
        "googledocs", "googledrive", "dropbox", "box", "one_drive",
        "youtube", "canva", "figma",
    },
    "crm_agent": {
        "googlesheets", "airtable", "hubspot", "salesforce", "zoho",
        "pipedrive", "attio", "affinity", "freshdesk",
    },
    "sales_agent": {"linkedin"},
    "marketing_agent": {
        "mailchimp", "klaviyo", "brevo", "semrush", "googleanalytics",
        "googleads", "meta_ads",
    },
    "research_agent": {
        "composio_search", "tavily", "exa", "serpapi", "firecrawl", "apify",
        "scrapingbee", "browserbase_tool",
    },
    "ai_agent": {
        "openai", "gemini", "perplexityai", "elevenlabs", "mem0", "zenrows",
        "metatextai", "admakeai", "brain_graph", "entelligence", "datarobot",
    },
    "commerce_agent": {
        "stripe", "shopify", "paypal", "square", "razorpay", "gumroad",
        "lemon_squeezy",
    },
    "support_agent": {
        "zendesk", "intercom", "help_scout", "front", "gorgias", "zoho_desk",
        "botstar",
    },
    "browser_agent": set(),
}

EXPECTED_TOOLKIT_COUNT = len(set().union(*EXPECTED_TOOLKITS.values()))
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
            Toolkit.objects.get(slug="github").domains,
            ["dev_tools", "it"],
        )
        self.assertEqual(
            Toolkit.objects.get(slug="hubspot").domains, ["crm"]
        )
        self.assertEqual(
            Toolkit.objects.get(slug="notion").domains,
            ["productivity"],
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
                "bitbucket",
                "jira",
                "linear",
                "sentry",
                "vercel",
                "supabase",
                "posthog",
            ],
        )
        self.assertEqual(
            [link.priority for link in links],
            [(index + 1) * 10 for index in range(len(links))],
        )

    def test_retired_zoho_crm_slug_is_disabled(self):
        Toolkit.objects.create(slug="zoho_crm", name="Zoho Crm", is_enabled=True)

        self.run_seed()

        self.assertFalse(Toolkit.objects.get(slug="zoho_crm").is_enabled)
        self.assertTrue(Toolkit.objects.get(slug="zoho").is_enabled)

    def test_seed_reactivates_inactive_seeded_agent(self):
        Agent.objects.filter(agent_id="it_agent").update(is_active=False)

        self.run_seed()

        self.assertTrue(Agent.objects.get(agent_id="it_agent").is_active)

    def test_security_ops_has_only_defensive_administrative_toolkits(self):
        self.run_seed()

        self.assertEqual(
            EXPECTED_TOOLKITS["security_ops_agent"],
            {
                # Monitoring, ticketing, vulnerability findings and directory
                # admin only. No secret stores (e.g. password vaults) and no
                # offensive or unrestricted infrastructure-control toolkits.
                "datadog",
                "cloudflare",
                "pagerduty",
                "snyk",
                "servicenow",
                "freshservice",
                "jumpcloud",
            },
        )

    def test_every_app_has_exactly_one_owner(self):
        self.run_seed()

        seen = {}
        for agent_id, slugs in EXPECTED_TOOLKITS.items():
            for slug in slugs:
                self.assertNotIn(slug, seen, f"{slug}: {seen.get(slug)} and {agent_id}")
                seen[slug] = agent_id
