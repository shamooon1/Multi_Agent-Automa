from django.test import TestCase

from engine.models import Agent, AgentToolkit, AgentToolPermission, ManagedTool, Toolkit
from engine.services.tool_grants import auto_grant, auto_pick_tools

SHEETS = [
    "GOOGLESHEETS_GET_SHEET_NAMES", "GOOGLESHEETS_BATCH_GET",
    "GOOGLESHEETS_VALUES_GET", "GOOGLESHEETS_ADD_SHEET",
    "GOOGLESHEETS_LOOKUP_SPREADSHEET_ROW", "GOOGLESHEETS_SEARCH_SPREADSHEETS",
    "GOOGLESHEETS_GET_SPREADSHEET_INFO", "GOOGLESHEETS_FIND_REPLACE",
    "GOOGLESHEETS_FORMAT_CELL", "GOOGLESHEETS_GET_CONDITIONAL_FORMAT_RULES",
    "GOOGLESHEETS_GET_DATA_VALIDATION_RULES", "GOOGLESHEETS_AGGREGATE_COLUMN_DATA",
    "GOOGLESHEETS_VALUES_UPDATE", "GOOGLESHEETS_BATCH_UPDATE",
    "GOOGLESHEETS_SPREADSHEETS_VALUES_APPEND",
    "GOOGLESHEETS_CREATE_GOOGLE_SHEET1", "GOOGLESHEETS_CREATE_SPREADSHEET_ROW",
    "GOOGLESHEETS_DELETE_SHEET", "GOOGLESHEETS_CLEAR_VALUES",
]


class AutoPickTests(TestCase):
    def setUp(self):
        self.toolkit = Toolkit.objects.create(
            slug="googlesheets", name="Google Sheets", sync_status=Toolkit.SYNC_SYNCED
        )
        for slug in SHEETS:
            ManagedTool.objects.create(toolkit=self.toolkit, slug=slug, name=slug)

    def test_create_and_append_tools_are_always_picked(self):
        picked = auto_pick_tools(self.toolkit)
        self.assertIn("GOOGLESHEETS_CREATE_GOOGLE_SHEET1", picked)
        self.assertIn("GOOGLESHEETS_SPREADSHEETS_VALUES_APPEND", picked)

    def test_destructive_tools_are_never_picked(self):
        picked = auto_pick_tools(self.toolkit)
        self.assertNotIn("GOOGLESHEETS_DELETE_SHEET", picked)
        self.assertNotIn("GOOGLESHEETS_CLEAR_VALUES", picked)

    def test_top_up_repairs_existing_grants_without_removing(self):
        agent = Agent.objects.create(
            agent_id="topup_agent", name="T", description="t", system_prompt="t"
        )
        AgentToolkit.objects.create(agent=agent, toolkit=self.toolkit)
        old = ManagedTool.objects.get(slug="GOOGLESHEETS_GET_SHEET_NAMES")
        AgentToolPermission.objects.create(agent=agent, tool=old)

        self.assertEqual(auto_grant("topup_agent"), [])  # default leaves it alone
        auto_grant("topup_agent", top_up=True)

        granted = set(
            AgentToolPermission.objects.filter(agent=agent, is_enabled=True)
            .values_list("tool__slug", flat=True)
        )
        self.assertIn("GOOGLESHEETS_GET_SHEET_NAMES", granted)
        self.assertIn("GOOGLESHEETS_CREATE_GOOGLE_SHEET1", granted)
        self.assertNotIn("GOOGLESHEETS_DELETE_SHEET", granted)
