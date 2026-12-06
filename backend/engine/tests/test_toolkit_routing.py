"""Capability-aware routing: roster apps, rerouting, and missing-app errors."""

from django.test import SimpleTestCase, TestCase

from engine.graph.schemas import AgentDescriptor, Plan, PlanningResult
from engine.graph.supervisor.validation import (
    route_steps_by_toolkit,
    validate_plan,
)
from engine.models import (
    Agent,
    AgentToolPermission,
    AgentToolkit,
    ManagedTool,
    Toolkit,
)
from engine.registry.agents import agent_toolkit_map
from engine.services.planning import PlanningService
from engine.services.tool_selection import ToolSelectionService

ROSTER = (
    AgentDescriptor(agent_id="it_agent", name="IT", description="it", toolkits=["github", "jira"]),
    AgentDescriptor(agent_id="crm_agent", name="CRM", description="crm", toolkits=["airtable", "googlesheets"]),
    AgentDescriptor(agent_id="hr_agent", name="HR", description="hr", toolkits=["gmail"]),
    AgentDescriptor(agent_id="browser_agent", name="Browser", description="web", toolkits=[]),
)


def plan_with(*steps):
    return Plan.model_validate(
        {
            "needs_clarification": False,
            "unsupported_parts": [],
            "steps": [
                {
                    "id": f"step_{index}",
                    "agent_id": agent_id,
                    "instruction": "do it",
                    "depends_on": [],
                    "success_criteria": ["done"],
                    "selected_toolkit_slugs": slugs,
                }
                for index, (agent_id, slugs) in enumerate(steps, start=1)
            ],
        }
    )


class RerouteTests(SimpleTestCase):
    def test_step_is_moved_to_agent_that_has_the_app(self):
        plan = plan_with(("crm_agent", ["github"]))
        notes = route_steps_by_toolkit(plan, ROSTER)
        self.assertEqual(plan.steps[0].agent_id, "it_agent")
        self.assertIn("rerouted step_1 from crm_agent to it_agent", notes[0])
        self.assertEqual(validate_plan(plan, ROSTER), [])

    def test_display_names_are_normalized_to_slugs(self):
        plan = plan_with(("hr_agent", ["Google Sheets"]))
        route_steps_by_toolkit(plan, ROSTER)
        self.assertEqual(plan.steps[0].selected_toolkit_slugs, ["googlesheets"])
        self.assertEqual(plan.steps[0].agent_id, "crm_agent")

    def test_correct_routing_is_left_alone(self):
        plan = plan_with(("it_agent", ["github"]), ("hr_agent", ["gmail"]))
        self.assertEqual(route_steps_by_toolkit(plan, ROSTER), [])
        self.assertEqual([s.agent_id for s in plan.steps], ["it_agent", "hr_agent"])

    def test_step_needing_apps_of_two_agents_fails_validation(self):
        plan = plan_with(("it_agent", ["github", "gmail"]))
        route_steps_by_toolkit(plan, ROSTER)
        errors = validate_plan(plan, ROSTER)
        self.assertTrue(errors[0].startswith("agent_lacks_toolkit:step_1:it_agent:gmail"))

    def test_unknown_app_is_not_a_validation_error(self):
        plan = plan_with(("crm_agent", ["salesforce"]))
        route_steps_by_toolkit(plan, ROSTER)
        self.assertEqual(validate_plan(plan, ROSTER), [])


class FakeSelection:
    def __init__(self):
        self.calls = []

    def select_tools_for_task(self, agent_id, instruction, **kwargs):
        from engine.services.tool_selection import ToolSelectionResult

        self.calls.append((agent_id, kwargs.get("toolkit_slugs")))
        slugs = list(kwargs.get("toolkit_slugs") or [])
        return ToolSelectionResult(
            agent_id=agent_id,
            selected_toolkit_slugs=slugs,
            selected_tool_ids=[f"{slug.upper()}_TOOL" for slug in slugs],
            unavailable_tool_ids=[],
            missing_toolkits=[],
            selection_reason="fake",
        )


class PlanningServiceToolkitTests(SimpleTestCase):
    def service(self, plan, notes=()):
        def planner(prompt, roster):
            return PlanningResult(
                ok=True, status="planned", plan=plan, attempts=1, notes=list(notes)
            )

        self.selection = FakeSelection()
        return PlanningService(
            planner=planner,
            roster_loader=lambda: ROSTER,
            selection_service=self.selection,
        )

    def test_planned_app_is_passed_to_tool_selection(self):
        plan = plan_with(("it_agent", ["github"]), ("hr_agent", ["gmail"]))
        payload = self.service(plan, ["rerouted x"]).create_plan("go")
        self.assertTrue(payload["ok"], payload["errors"])
        self.assertEqual(
            self.selection.calls, [("it_agent", ["github"]), ("hr_agent", ["gmail"])]
        )
        self.assertEqual(payload["notes"], ["rerouted x"])

    def test_app_no_agent_has_stops_the_plan_with_clear_error(self):
        plan = plan_with(("crm_agent", ["salesforce"]))
        payload = self.service(plan).create_plan("go")
        self.assertFalse(payload["ok"])
        self.assertTrue(
            any(e.startswith("toolkit_not_available:salesforce") for e in payload["errors"])
        )
        self.assertIn("salesforce", payload["missing_toolkits"])


class RosterToolkitsTests(TestCase):
    def setUp(self):
        self.agent = Agent.objects.create(
            agent_id="roster_test_agent", name="T", description="t", system_prompt="t"
        )
        self.github = Toolkit.objects.create(slug="rt_github", name="GitHub")
        self.jira = Toolkit.objects.create(slug="rt_jira", name="Jira")
        for toolkit in (self.github, self.jira):
            AgentToolkit.objects.create(agent=self.agent, toolkit=toolkit)
        tool = ManagedTool.objects.create(
            toolkit=self.github, slug="RT_GITHUB_LIST", name="List", is_enabled=True
        )
        AgentToolPermission.objects.create(agent=self.agent, tool=tool)
        # Jira is linked but has no granted tools, so it must not be listed.
        ManagedTool.objects.create(
            toolkit=self.jira, slug="RT_JIRA_FIND", name="Find", is_enabled=True
        )

    def test_only_apps_with_granted_tools_are_listed(self):
        self.assertEqual(agent_toolkit_map().get("roster_test_agent"), ["rt_github"])

    def test_disabled_link_hides_app(self):
        AgentToolkit.objects.filter(agent=self.agent, toolkit=self.github).update(
            is_enabled=False
        )
        self.assertIsNone(agent_toolkit_map().get("roster_test_agent"))

    def test_selection_uses_planned_app_over_text(self):
        jira_tool = ManagedTool.objects.get(slug="RT_JIRA_FIND")
        AgentToolPermission.objects.create(agent=self.agent, tool=jira_tool)
        result = ToolSelectionService().select_tools_for_task(
            "roster_test_agent", "find users", toolkit_slugs=["rt_github"]
        )
        self.assertEqual(result.selected_tool_ids, ["RT_GITHUB_LIST"])
