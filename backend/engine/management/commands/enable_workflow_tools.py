"""Enable a working default tool set and grant it to the domain agents.

Synced Composio tools are imported disabled and agents are deny-by-default,
so a fresh database cannot execute any workflow until tools are enabled and
granted per agent. This command does that for a curated, reviewed set of
tools. It is idempotent and never deletes or disables anything.

Usage:
    python manage.py enable_workflow_tools
    python manage.py enable_workflow_tools --agent it_agent --tools GITHUB_GET_A_USER,GITHUB_LIST_COMMITS
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from engine.models import (
    Agent,
    AgentToolPermission,
    AgentToolkit,
    ManagedTool,
    Toolkit,
)

# agent_id -> list of (tool_slug, is_default). Default tools are always offered
# to the agent; the rest are offered when they match the task text.
GITHUB_READ = [
    ("GITHUB_LIST_REPOSITORIES_FOR_A_USER", True),
    ("GITHUB_GET_A_USER", True),
    ("GITHUB_LIST_REPOSITORIES_FOR_THE_AUTHENTICATED_USER", False),
    ("GITHUB_GET_THE_AUTHENTICATED_USER", False),
    ("GITHUB_GET_A_REPOSITORY", False),
    ("GITHUB_LIST_REPOSITORY_LANGUAGES", False),
    ("GITHUB_SEARCH_REPOSITORIES", False),
    ("GITHUB_LIST_REPOSITORIES_FOR_AN_ORGANIZATION", False),
    ("GITHUB_LIST_COMMITS", False),
    ("GITHUB_LIST_REPOSITORY_ISSUES", False),
]
GITHUB_WRITE = [
    ("GITHUB_CREATE_AN_ISSUE", False),
]
GMAIL = [
    ("GMAIL_SEND_EMAIL", True),
    ("GMAIL_CREATE_EMAIL_DRAFT", False),
    ("GMAIL_GET_PROFILE", False),
    ("GMAIL_FETCH_EMAILS", False),
]

# Slugs below were checked against the synced catalog.
GOOGLE_SHEETS = [
    ("GOOGLESHEETS_CREATE_GOOGLE_SHEET1", True),
    ("GOOGLESHEETS_SPREADSHEETS_VALUES_APPEND", True),
    ("GOOGLESHEETS_VALUES_GET", False),
    ("GOOGLESHEETS_BATCH_GET", False),
    ("GOOGLESHEETS_BATCH_UPDATE", False),
    ("GOOGLESHEETS_VALUES_UPDATE", False),
    ("GOOGLESHEETS_ADD_SHEET", False),
    ("GOOGLESHEETS_SEARCH_SPREADSHEETS", False),
    ("GOOGLESHEETS_GET_SPREADSHEET_INFO", False),
    ("GOOGLESHEETS_GET_SHEET_NAMES", False),
    ("GOOGLESHEETS_LOOKUP_SPREADSHEET_ROW", False),
    ("GOOGLESHEETS_CREATE_SPREADSHEET_ROW", False),
    ("GOOGLESHEETS_UPSERT_ROWS", False),
    ("GOOGLESHEETS_SHEET_FROM_JSON", False),
]
AIRTABLE = [
    ("AIRTABLE_LIST_BASES", True),
    ("AIRTABLE_GET_BASE_SCHEMA", False),
    ("AIRTABLE_LIST_RECORDS", True),
    ("AIRTABLE_GET_RECORD", False),
    ("AIRTABLE_CREATE_RECORD", False),
    ("AIRTABLE_CREATE_MULTIPLE_RECORDS", False),
    ("AIRTABLE_UPDATE_RECORD", False),
    ("AIRTABLE_UPDATE_MULTIPLE_RECORDS", False),
]

# Must follow TOOLKIT_OWNERS: each app is granted only to its owner agent.
PRESET = {
    "it_agent": GITHUB_READ + GITHUB_WRITE,
    "hr_agent": GMAIL,
    "crm_agent": GOOGLE_SHEETS + AIRTABLE,
}

# Toolkits each preset agent needs a grant for.
TOOLKIT_FOR_PREFIX = {
    "GITHUB_": "github",
    "GMAIL_": "gmail",
    "GOOGLESHEETS_": "googlesheets",
    "AIRTABLE_": "airtable",
}


from engine.services.tool_grants import auto_grant, auto_pick_tools  # noqa: F401


def _toolkit_slug_for(tool_slug: str):
    for prefix, slug in TOOLKIT_FOR_PREFIX.items():
        if tool_slug.startswith(prefix):
            return slug
    return None


class Command(BaseCommand):
    help = "Enable a curated tool set and grant it to the domain agents."

    def add_arguments(self, parser):
        parser.add_argument("--agent", help="Only configure this agent id.")
        parser.add_argument(
            "--auto",
            action="store_true",
            help=(
                "For every synced toolkit linked to an agent that has no tool "
                "grants for it yet, enable a bounded non-destructive tool set."
            ),
        )
        parser.add_argument(
            "--top-up",
            action="store_true",
            help="With --auto: also add missing safe tools to existing grants.",
        )
        parser.add_argument(
            "--list",
            dest="list_toolkit",
            help="Print the tool slugs of one synced toolkit and exit.",
        )
        parser.add_argument(
            "--tools",
            help="Comma-separated tool slugs to grant to --agent instead of the preset.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        agent_filter = options.get("agent")
        custom = options.get("tools")

        if options.get("list_toolkit"):
            toolkit = Toolkit.objects.filter(slug=options["list_toolkit"]).first()
            if toolkit is None:
                raise CommandError(f"unknown toolkit: {options['list_toolkit']}")
            for tool in toolkit.tools.order_by("slug"):
                self.stdout.write(tool.slug)
            return

        if options.get("auto"):
            self._auto(agent_filter, options.get("top_up", False))
            return

        if custom and not agent_filter:
            raise CommandError("--tools requires --agent")

        if custom:
            plan = {
                agent_filter: [
                    (slug.strip(), False)
                    for slug in custom.split(",")
                    if slug.strip()
                ]
            }
        else:
            plan = {
                agent_id: tools
                for agent_id, tools in PRESET.items()
                if not agent_filter or agent_id == agent_filter
            }

        granted = 0
        missing = []
        for agent_id, tools in plan.items():
            try:
                agent = Agent.objects.get(pk=agent_id)
            except Agent.DoesNotExist:
                self.stdout.write(self.style.WARNING(f"skip unknown agent {agent_id}"))
                continue

            for tool_slug, is_default in tools:
                tool = (
                    ManagedTool.objects.select_related("toolkit")
                    .filter(slug=tool_slug)
                    .first()
                )
                if tool is None:
                    missing.append(tool_slug)
                    continue

                if not tool.is_enabled:
                    tool.is_enabled = True
                    tool.save(update_fields=["is_enabled", "updated_at"])
                toolkit = tool.toolkit
                if not toolkit.is_enabled:
                    toolkit.is_enabled = True
                    toolkit.save(update_fields=["is_enabled", "updated_at"])

                link, _ = AgentToolkit.objects.get_or_create(
                    agent=agent,
                    toolkit=toolkit,
                    defaults={"is_enabled": True, "priority": 10},
                )
                if not link.is_enabled:
                    link.is_enabled = True
                    link.save(update_fields=["is_enabled"])

                permission, created = AgentToolPermission.objects.get_or_create(
                    agent=agent,
                    tool=tool,
                    defaults={"is_enabled": True, "is_default": is_default},
                )
                changed = []
                if not permission.is_enabled:
                    permission.is_enabled = True
                    changed.append("is_enabled")
                if is_default and not permission.is_default:
                    permission.is_default = True
                    changed.append("is_default")
                if changed:
                    permission.save(update_fields=changed)
                granted += 1
                self.stdout.write(f"  {agent_id}: {tool_slug}{' (default)' if is_default else ''}")

        self.stdout.write(self.style.SUCCESS(f"Granted {granted} tool permissions."))
        if missing:
            unique = sorted(set(missing))
            toolkits = sorted({t for t in (_toolkit_slug_for(s) for s in unique) if t})
            self.stdout.write(
                self.style.WARNING(
                    "Not in the local catalog (skipped): "
                    + ", ".join(unique)
                    + (
                        f". Sync these toolkits on the Toolkits page and re-run: {', '.join(toolkits)}"
                        if toolkits
                        else ""
                    )
                )
            )

    def _auto(self, agent_filter, top_up=False):
        changes = auto_grant(agent_filter, top_up=top_up)
        for change in changes:
            self.stdout.write(
                f"  {change['agent_id']}: {change['toolkit_slug']} -> {change['tool_count']} tools"
            )
        total = sum(int(change["tool_count"]) for change in changes)
        self.stdout.write(self.style.SUCCESS(f"Auto-granted {total} tool permissions."))
        self.stdout.write(
            "Toolkits still 'pending' were skipped: sync them on the Toolkits page first."
        )
