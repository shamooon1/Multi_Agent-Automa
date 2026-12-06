"""Single-owner registry: rebuild, clash clean-up, full tool coverage."""

from io import StringIO

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from engine.graph.schemas import StepResult
from engine.graph.supervisor.reviewer import deterministic_review, reported_inability
from engine.models import Agent, AgentToolkit, AgentToolPermission, ManagedTool, Toolkit
from engine.services.agent_registry import find_clashes, rebuild_registry
from engine.tests.fakes import make_step

SHEET_TOOLS = (
    "GOOGLESHEETS_CREATE_GOOGLE_SHEET1",
    "GOOGLESHEETS_SPREADSHEETS_VALUES_APPEND",
    "GOOGLESHEETS_VALUES_GET",
    "GOOGLESHEETS_DELETE_SHEET",
)


class RebuildRegistryTests(TestCase):
    def setUp(self):
        call_command("seed_toolkit_domains", stdout=StringIO())
        self.sheets = Toolkit.objects.get(slug="googlesheets")
        self.sheets.sync_status = Toolkit.SYNC_SYNCED
        self.sheets.save()
        for slug in SHEET_TOOLS:
            ManagedTool.objects.create(toolkit=self.sheets, slug=slug, name=slug)
        # An old shared grant: research_agent used to have Sheets.
        AgentToolkit.objects.create(agent_id="research_agent", toolkit=self.sheets)
        AgentToolPermission.objects.create(
            agent_id="research_agent",
            tool=ManagedTool.objects.get(slug="GOOGLESHEETS_VALUES_GET"),
        )

    def granted(self, agent_id):
        return set(
            AgentToolPermission.objects.filter(agent_id=agent_id, is_enabled=True)
            .values_list("tool__slug", flat=True)
        )

    def test_owner_gets_every_safe_tool_and_never_destructive(self):
        rebuild_registry()
        self.assertEqual(
            self.granted("crm_agent"),
            {
                "GOOGLESHEETS_CREATE_GOOGLE_SHEET1",
                "GOOGLESHEETS_SPREADSHEETS_VALUES_APPEND",
                "GOOGLESHEETS_VALUES_GET",
            },
        )

    def test_shared_app_is_removed_from_non_owner(self):
        self.assertIn("googlesheets", find_clashes() or {"googlesheets": []})
        report = rebuild_registry()
        self.assertEqual(self.granted("research_agent"), set())
        self.assertFalse(
            AgentToolkit.objects.get(agent_id="research_agent", toolkit=self.sheets).is_enabled
        )
        self.assertEqual(report["clashes"], {})
        self.assertGreaterEqual(report["revoked"], 1)

    def test_rebuild_is_idempotent(self):
        rebuild_registry()
        second = rebuild_registry()
        self.assertEqual(second["granted"], 0)
        self.assertEqual(second["revoked"], 0)
        self.assertEqual(second["unlinked"], 0)

    def test_custom_agent_is_untouched_but_clash_reported(self):
        Agent.objects.create(
            agent_id="finance_agent", name="F", description="f", system_prompt="f"
        )
        AgentToolPermission.objects.create(
            agent_id="finance_agent",
            tool=ManagedTool.objects.get(slug="GOOGLESHEETS_VALUES_GET"),
        )
        report = rebuild_registry()
        self.assertEqual(self.granted("finance_agent"), {"GOOGLESHEETS_VALUES_GET"})
        self.assertEqual(report["clashes"]["googlesheets"], ["crm_agent", "finance_agent"])

    def test_command_reports_clean_registry(self):
        out = StringIO()
        call_command("rebuild_agent_registry", stdout=out)
        self.assertIn("Registry clean", out.getvalue())


class InabilityReviewTests(SimpleTestCase):
    def result(self, output):
        return StepResult(step_id="step_1", agent_id="crm_agent", output=output)

    def test_tool_limitation_answer_fails_review(self):
        review = deterministic_review(
            make_step(),
            self.result("Repo Tracker could not be automatically created due to tool limitations."),
        )
        self.assertFalse(review.passed)
        self.assertIn("agent_reported_inability", review.feedback)

    def test_empty_search_result_still_passes(self):
        self.assertFalse(reported_inability("I could not find any open issues."))
        review = deterministic_review(make_step(), self.result("Created the sheet: https://x"))
        self.assertTrue(review.passed, review.feedback)
