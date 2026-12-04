"""Seed the initial database-managed toolkit domains.

The command is intentionally conservative: it ensures the seven domain agents,
their toolkits, and the agent-to-toolkit grants exist without deleting custom
records. It is safe to run repeatedly.
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from engine.models import Agent, AgentToolkit, Toolkit


AGENT_SPECS = (
    {
        "agent_id": "it_agent",
        "name": "IT & Engineering Agent",
        "domain": "it",
        "description": (
            "Handles software engineering, DevOps, source control, issue tracking, "
            "observability, deployment platforms, and technical documentation."
        ),
        "system_prompt": (
            "You are the IT & Engineering Agent. Use only approved engineering and "
            "operations tools, prefer conservative defaults, and summarize outcomes."
        ),
        "toolkits": (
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
        ),
    },
    {
        "agent_id": "crm_agent",
        "name": "CRM & Customer Relations Agent",
        "domain": "crm",
        "description": (
            "Handles contacts, leads, deals, pipeline tracking, and customer "
            "communications in CRM, spreadsheet, and messaging tools."
        ),
        "system_prompt": (
            "You are the CRM & Customer Relations Agent. Verify records before "
            "creating or updating them and summarize every change."
        ),
        "toolkits": (
            "hubspot",
            "salesforce",
            "pipedrive",
            "zoho_crm",
            "airtable",
            "googlesheets",
            "whatsapp",
        ),
    },
    {
        "agent_id": "sales_agent",
        "name": "Sales Agent",
        "domain": "sales",
        "description": (
            "Handles sales outreach, email and calendar coordination, social "
            "prospecting, and pipeline updates."
        ),
        "system_prompt": (
            "You are the Sales Agent. Draft external communications before sending "
            "and require explicit approval for publication where configured."
        ),
        "toolkits": (
            "gmail",
            "outlook",
            "linkedin",
            "hubspot",
            "googlecalendar",
            "slack",
            "googlesheets",
        ),
    },
    {
        "agent_id": "marketing_agent",
        "name": "Marketing Agent",
        "domain": "marketing",
        "description": (
            "Handles marketing campaigns, social content, creative assets, email "
            "marketing, advertising platforms, and campaign analytics."
        ),
        "system_prompt": (
            "You are the Marketing Agent. Prepare campaign assets and drafts, avoid "
            "unauthorized publishing or ad spend, and summarize campaign outcomes."
        ),
        "toolkits": (
            "linkedin",
            "canva",
            "mailchimp",
            "hubspot",
            "googleanalytics",
            "googleads",
            "meta_ads",
            "youtube",
            "slack",
        ),
    },
    {
        "agent_id": "hr_agent",
        "name": "HR & Administrative Agent",
        "domain": "hr",
        "description": (
            "Handles human resources administration, employee communications, "
            "calendars, documents, and internal knowledge."
        ),
        "system_prompt": (
            "You are the HR & Administrative Agent. Use professional language, "
            "protect sensitive employee data, and summarize actions."
        ),
        "toolkits": (
            "gmail",
            "outlook",
            "microsoft365",
            "googlecalendar",
            "googledrive",
            "googledocs",
            "notion",
        ),
    },
    {
        "agent_id": "research_agent",
        "name": "Research Agent",
        "domain": "research",
        "description": (
            "Answers research questions using web search, internal documents, "
            "spreadsheets, and knowledge bases without external side effects."
        ),
        "system_prompt": (
            "You are the Research Agent. Ground answers in retrieved material, cite "
            "sources when available, and avoid write actions."
        ),
        "toolkits": (
            "web_search",
            "notion",
            "googledrive",
            "googledocs",
            "googlesheets",
        ),
    },
    {
        "agent_id": "security_ops_agent",
        "name": "Security Operations Agent",
        "domain": "security_ops",
        "description": (
            "Supports defensive and administrative security operations such as "
            "reviewing alerts, issues, audit logs, and incident documentation. It is "
            "not permitted to use offensive-security or unrestricted infrastructure "
            "control tools."
        ),
        "system_prompt": (
            "You are the Security Operations Agent. Work only on defensive and "
            "administrative security tasks. Never perform offensive security actions "
            "or unrestricted infrastructure control, and summarize findings."
        ),
        "toolkits": (
            "jira",
            "slack",
            "github",
            "sentry",
            "datadog",
            "cloudflare",
        ),
    },
)

AGENT_IDS = tuple(spec["agent_id"] for spec in AGENT_SPECS)


def display_name(slug: str) -> str:
    """Turn a toolkit slug into a stable human-readable name."""
    return slug.replace("_", " ").title()


def toolkit_domains() -> dict:
    """Map each toolkit slug to the domains that reference it."""
    domains = {}
    for spec in AGENT_SPECS:
        domain = spec["domain"]
        for slug in spec["toolkits"]:
            bucket = domains.setdefault(slug, [])
            if domain not in bucket:
                bucket.append(domain)
    return domains


class Command(BaseCommand):
    help = "Idempotently seed the initial agent toolkit domains."

    @transaction.atomic
    def handle(self, *args, **options):
        agents_created = 0
        toolkits_created = 0
        links_created = 0

        domain_map = toolkit_domains()
        toolkits = {}
        for slug, domains in domain_map.items():
            toolkit, created = Toolkit.objects.update_or_create(
                slug=slug,
                defaults={
                    "name": display_name(slug),
                    "domains": domains,
                    "is_enabled": True,
                },
            )
            toolkits[slug] = toolkit
            toolkits_created += int(created)

        for spec in AGENT_SPECS:
            defaults = {
                "name": spec["name"],
                "description": spec["description"],
                "system_prompt": spec["system_prompt"],
                "is_active": True,
            }
            agent, created = Agent.objects.get_or_create(
                agent_id=spec["agent_id"],
                defaults=defaults,
            )
            agents_created += int(created)
            if not created and not agent.is_active:
                agent.is_active = True
                agent.save(update_fields=["is_active"])

            for index, slug in enumerate(spec["toolkits"]):
                _, link_created = AgentToolkit.objects.update_or_create(
                    agent=agent,
                    toolkit=toolkits[slug],
                    defaults={
                        "is_enabled": True,
                        "priority": (index + 1) * 10,
                    },
                )
                links_created += int(link_created)

        self.stdout.write(
            self.style.SUCCESS(
                "Seeded toolkit domains: "
                f"{agents_created} agents created, "
                f"{toolkits_created} toolkits created, "
                f"{links_created} agent-toolkit links created."
            )
        )
