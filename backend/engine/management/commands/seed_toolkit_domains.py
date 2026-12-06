"""Seed the initial database-managed toolkit domains.

The command is intentionally conservative: it ensures the domain agents,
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
            "Handles software engineering and developer tools: GitHub, GitLab "
            "and Bitbucket repositories, issues and pull requests, Jira and Linear "
            "issues, Sentry errors, Vercel deployments, Supabase databases and "
            "PostHog product analytics."
        ),
        "system_prompt": (
            "You are the IT & Engineering Agent. Use only approved engineering and "
            "operations tools, prefer conservative defaults, and summarize outcomes."
        ),
    },
    {
        "agent_id": "crm_agent",
        "name": "CRM & Customer Relations Agent",
        "domain": "crm",
        "description": (
            "Handles customer records and spreadsheets: contacts, leads and deals "
            "in HubSpot, Salesforce, Zoho CRM, Pipedrive, Attio and Affinity, "
            "Freshdesk contacts and tickets, Airtable bases, and Google Sheets "
            "(create spreadsheets, add or update rows, read data)."
        ),
        "system_prompt": (
            "You are the CRM & Customer Relations Agent. Verify records before "
            "creating or updating them and summarize every change."
        ),
    },
    {
        "agent_id": "sales_agent",
        "name": "Sales Agent",
        "domain": "sales",
        "description": (
            "Handles sales prospecting and social selling on LinkedIn: finding "
            "people and companies and drafting or publishing LinkedIn posts."
        ),
        "system_prompt": (
            "You are the Sales Agent. Draft external communications before sending "
            "and require explicit approval for publication where configured."
        ),
    },
    {
        "agent_id": "marketing_agent",
        "name": "Marketing Agent",
        "domain": "marketing",
        "description": (
            "Handles marketing: email campaigns and audiences in Mailchimp, "
            "Klaviyo and Brevo, SEO and keyword research with Semrush, Google "
            "Analytics reports, and Google Ads and Meta Ads campaigns."
        ),
        "system_prompt": (
            "You are the Marketing Agent. Prepare campaign assets and drafts, avoid "
            "unauthorized publishing or ad spend, and summarize campaign outcomes."
        ),
    },
    {
        "agent_id": "hr_agent",
        "name": "HR, Admin & Email Agent",
        "domain": "hr",
        "description": (
            "Handles email and internal communication: sending, reading and "
            "searching email in Gmail and Outlook, Microsoft 365, and Slack "
            "messages and channel announcements. Use it for any step that sends or "
            "reads email or posts to Slack."
        ),
        "system_prompt": (
            "You are the HR, Admin & Email Agent. Use professional language, "
            "protect sensitive employee data, and summarize actions."
        ),
    },
    {
        "agent_id": "research_agent",
        "name": "Research Agent",
        "domain": "research",
        "description": (
            "Answers research questions from the web: searches (Tavily, Exa, "
            "SerpApi, Composio Search) and scrapes or crawls pages (Firecrawl, "
            "Apify, ScrapingBee, Browserbase). Read-only; it does not create files "
            "or send messages."
        ),
        "system_prompt": (
            "You are the Research Agent. Ground answers in retrieved material, cite "
            "sources when available, and avoid write actions."
        ),
    },
    {
        "agent_id": "security_ops_agent",
        "name": "Security Operations Agent",
        "domain": "security_ops",
        "description": (
            "Handles IT and security operations: PagerDuty incidents and on-call, "
            "Datadog monitoring, Cloudflare, Snyk vulnerability findings, ServiceNow "
            "and Freshservice IT tickets, and JumpCloud users and devices. Defensive "
            "and administrative work only; no offensive-security tools."
        ),
        "system_prompt": (
            "You are the Security Operations Agent. Work only on defensive and "
            "administrative security tasks. Never perform offensive security actions "
            "or unrestricted infrastructure control, and summarize findings."
        ),
    },
    {
        "agent_id": "browser_agent",
        "name": "Browser Agent",
        "domain": "browsing",
        "description": (
            "Operates a real web browser for websites that no app integration "
            "covers: opens sites, searches within them, clicks through pages, "
            "fills ordinary non-sensitive forms and reads information such as "
            "prices, listings, articles, schedules or contact details. Use it for "
            "'go to <website>', 'check on <site>', 'find on the page'. It cannot "
            "sign in, enter passwords, pay, buy, check out or delete anything."
        ),
        "system_prompt": (
            "You are the Browser Agent. Browse public websites to complete the task "
            "and report only facts you saw on the pages."
        ),
    },
    {
        "agent_id": "productivity_agent",
        "name": "Productivity Agent",
        "domain": "productivity",
        "description": (
            "Handles tasks, projects, notes and scheduling: Notion pages and "
            "databases, Google Calendar events, Google Tasks, Todoist, Trello boards, "
            "Asana and ClickUp tasks, Monday.com boards, Calendly scheduling and Zoom "
            "meetings."
        ),
        "system_prompt": (
            "You are the Productivity Agent. Create and organize tasks, projects, "
            "notes and meetings exactly as asked and summarize what changed."
        ),
    },
    {
        "agent_id": "ai_agent",
        "name": "AI Agent",
        "domain": "ai",
        "description": (
            "Uses AI services as tools: OpenAI and Google Gemini for text and "
            "image generation, Perplexity for answered search, ElevenLabs for "
            "text-to-speech, Mem0 for long-term memory, ZenRows for AI web "
            "scraping, MetatextAI for custom text models, AdMakeAI for ad "
            "creatives, BrainGraph knowledge graphs, Entelligence code-repository "
            "Q&A, and DataRobot machine-learning projects and predictions."
        ),
        "system_prompt": (
            "You are the AI Agent. Call AI provider tools to generate or transform "
            "content, keep prompts faithful to the request, and return the output."
        ),
    },
    {
        "agent_id": "content_agent",
        "name": "Content & Files Agent",
        "domain": "content_files",
        "description": (
            "Handles documents, files and media: Google Docs and Google Drive, "
            "Dropbox, Box, OneDrive, YouTube videos and channels, Canva designs and "
            "Figma files."
        ),
        "system_prompt": (
            "You are the Content & Files Agent. Create, find, organize and share "
            "documents and files as asked, and return links to what you produced."
        ),
    },
    {
        "agent_id": "commerce_agent",
        "name": "Commerce & Payments Agent",
        "domain": "commerce_payments",
        "description": (
            "Handles online stores and payments: Stripe customers, invoices and "
            "payments, Shopify products and orders, PayPal, Square, Razorpay, "
            "Gumroad and Lemon Squeezy sales."
        ),
        "system_prompt": (
            "You are the Commerce & Payments Agent. Prefer read-only lookups, never "
            "move money or issue refunds unless explicitly asked, and summarize "
            "every change."
        ),
    },
    {
        "agent_id": "support_agent",
        "name": "Customer Support Agent",
        "domain": "customer_support",
        "description": (
            "Handles customer support tickets, conversations and chatbots: "
            "Zendesk, Intercom, Help Scout, Front, Gorgias, Zoho Desk and BotStar."
        ),
        "system_prompt": (
            "You are the Customer Support Agent. Look up tickets and conversations, "
            "draft polite replies, and only send or close tickets when asked."
        ),
    },
    {
        "agent_id": "communication_agent",
        "name": "Communication Agent",
        "domain": "communication",
        "description": (
            "Handles phone calls, SMS and chat messaging: AgentPhone AI phone "
            "numbers and calls, Dialpad calls, SMS and contacts, and WhatsApp "
            "messages. Use for calling, texting or WhatsApp-messaging people."
        ),
        "system_prompt": (
            "You are the Communication Agent. Confirm the recipient and message "
            "content, never call or message anyone the user did not name, and "
            "summarize what was sent."
        ),
    },
)


# The single source of truth for "which agent may use which app".
# Every toolkit has exactly ONE owner, so the planner never has to guess
# between agents and an agent always has the full safe tool set of its apps.
TOOLKIT_OWNERS = {
    "it_agent": (
        "github", "gitlab", "bitbucket", "jira", "linear", "sentry",
        "vercel", "supabase", "posthog",
    ),
    "security_ops_agent": (
        "datadog", "cloudflare", "pagerduty", "snyk", "servicenow",
        "freshservice", "jumpcloud",
    ),
    "hr_agent": ("gmail", "outlook", "microsoft365", "slack"),
    "communication_agent": ("whatsapp", "agentphone", "dialpad"),
    "productivity_agent": (
        "notion", "googlecalendar", "googletasks", "todoist", "trello",
        "asana", "clickup", "monday", "calendly", "zoom",
    ),
    "content_agent": (
        "googledocs", "googledrive", "dropbox", "box", "one_drive",
        "youtube", "canva", "figma",
    ),
    "crm_agent": (
        "googlesheets", "airtable", "hubspot", "salesforce", "zoho",
        "pipedrive", "attio", "affinity", "freshdesk",
    ),
    "sales_agent": ("linkedin",),
    "marketing_agent": (
        "mailchimp", "klaviyo", "brevo", "semrush", "googleanalytics",
        "googleads", "meta_ads",
    ),
    "research_agent": (
        "composio_search", "tavily", "exa", "serpapi", "firecrawl", "apify",
        "scrapingbee", "browserbase_tool",
    ),
    "ai_agent": (
        "openai", "gemini", "perplexityai", "elevenlabs", "mem0", "zenrows",
        "metatextai", "admakeai", "brain_graph", "entelligence", "datarobot",
    ),
    "commerce_agent": (
        "stripe", "shopify", "paypal", "square", "razorpay", "gumroad",
        "lemon_squeezy",
    ),
    "support_agent": (
        "zendesk", "intercom", "help_scout", "front", "gorgias", "zoho_desk",
        "botstar",
    ),
    "browser_agent": (),
}

AGENT_SPECS = tuple(
    {**spec, "toolkits": TOOLKIT_OWNERS.get(spec["agent_id"], ())}
    for spec in AGENT_SPECS
)


def toolkit_owner_map() -> dict:
    """toolkit slug -> owning agent_id. Raises if any app has two owners."""
    owners = {}
    for agent_id, slugs in TOOLKIT_OWNERS.items():
        for slug in slugs:
            if slug in owners:
                raise ValueError(
                    f"toolkit {slug} has two owners: {owners[slug]}, {agent_id}"
                )
            owners[slug] = agent_id
    return owners

# Slugs used by older versions of this seed that Composio does not have.
# They are disabled (not deleted) so links and history stay intact.
RETIRED_TOOLKIT_SLUGS = ("zoho_crm",)

# Catalog category shown on the Toolkits page (first domain label).
TOOLKIT_CATEGORIES = {
    "productivity": (
        "notion", "googlecalendar", "googletasks", "todoist", "trello",
        "asana", "clickup", "monday", "calendly", "zoom",
    ),
    "ai": (
        "openai", "gemini", "perplexityai", "elevenlabs", "mem0", "zenrows",
        "metatextai", "admakeai", "brain_graph", "entelligence", "datarobot",
    ),
    "crm": (
        "hubspot", "salesforce", "zoho", "pipedrive", "attio", "affinity",
        "freshdesk",
    ),
    "marketing": ("semrush", "mailchimp", "klaviyo", "brevo"),
    "communication": ("agentphone", "dialpad", "whatsapp"),
    "content_files": (
        "googledocs", "googledrive", "dropbox", "box", "one_drive",
        "youtube", "canva", "figma",
    ),
    "commerce_payments": (
        "stripe", "shopify", "paypal", "square", "razorpay", "gumroad",
        "lemon_squeezy",
    ),
    "customer_support": (
        "zendesk", "intercom", "freshdesk", "help_scout", "front",
        "gorgias", "zoho_desk", "botstar",
    ),
    "dev_tools": (
        "github", "gitlab", "bitbucket", "jira", "linear", "sentry",
        "vercel", "supabase", "posthog",
    ),
    "it_security": (
        "pagerduty", "datadog", "cloudflare", "snyk", "servicenow",
        "freshservice", "jumpcloud",
    ),
    "web_research": (
        "composio_search", "tavily", "exa", "serpapi", "firecrawl",
        "apify", "scrapingbee", "browserbase_tool",
    ),
}

DISPLAY_NAMES = {
    "one_drive": "OneDrive",
    "help_scout": "Help Scout",
    "lemon_squeezy": "Lemon Squeezy",
    "browserbase_tool": "Browserbase",
    "composio_search": "Composio Search",
    "perplexityai": "Perplexity AI",
    "elevenlabs": "ElevenLabs",
    "posthog": "PostHog",
    "pagerduty": "PagerDuty",
    "servicenow": "ServiceNow",
    "jumpcloud": "JumpCloud",
    "scrapingbee": "ScrapingBee",
    "openai": "OpenAI",
    "youtube": "YouTube",
    "clickup": "ClickUp",
    "googlecalendar": "Google Calendar",
    "googletasks": "Google Tasks",
    "googledocs": "Google Docs",
    "googledrive": "Google Drive",
    "googlesheets": "Google Sheets",
    "github": "GitHub",
    "gitlab": "GitLab",
    "zoho": "Zoho CRM",
    "zenrows": "ZenRows",
    "metatextai": "MetatextAI",
    "admakeai": "AdMakeAI",
    "brain_graph": "BrainGraph",
    "datarobot": "DataRobot",
    "agentphone": "AgentPhone",
    "botstar": "BotStar",
    "whatsapp": "WhatsApp",
    "hubspot": "HubSpot",
}

AGENT_IDS = tuple(spec["agent_id"] for spec in AGENT_SPECS)


def display_name(slug: str) -> str:
    """Turn a toolkit slug into a stable human-readable name."""
    if slug in DISPLAY_NAMES:
        return DISPLAY_NAMES[slug]
    return slug.strip("_").replace("_", " ").title()


def toolkit_domains() -> dict:
    """Map each toolkit slug to the domains that reference it."""
    domains = {}
    for category, slugs in TOOLKIT_CATEGORIES.items():
        for slug in slugs:
            domains.setdefault(slug, [])
            if category not in domains[slug]:
                domains[slug].append(category)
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

        Toolkit.objects.filter(slug__in=RETIRED_TOOLKIT_SLUGS).update(
            is_enabled=False
        )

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
