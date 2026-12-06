"""Make every app belong to exactly one agent and grant its safe tools."""

from django.core.management.base import BaseCommand

from engine.services.agent_registry import rebuild_registry


class Command(BaseCommand):
    help = "Rebuild the single-owner tool-to-agent registry."

    def handle(self, *args, **options):
        report = rebuild_registry()
        for change in report["changes"]:
            self.stdout.write(
                f"granted {change['tool_count']:>3} tools of "
                f"{change['toolkit_slug']} to {change['agent_id']}"
            )
        self.stdout.write(
            f"unlinked {report['unlinked']} shared app links, "
            f"disabled {report['revoked']} cross-agent grants."
        )
        if report["unsynced"]:
            self.stdout.write(
                "Not synced yet (no tools until you sync them): "
                + ", ".join(report["unsynced"])
            )
        if report["clashes"]:
            for slug, agents in report["clashes"].items():
                self.stdout.write(
                    self.style.WARNING(f"CLASH {slug}: {', '.join(agents)}")
                )
        else:
            self.stdout.write(self.style.SUCCESS("Registry clean: every app has one agent."))
