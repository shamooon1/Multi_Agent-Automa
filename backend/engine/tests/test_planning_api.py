"""Authenticated planning endpoint tests for engine orchestration."""

from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import resolve
from rest_framework.test import APIClient

from engine.graph.schemas import AgentDescriptor, Plan, PlanningResult
from engine.services.planning import PlanningService
from engine.services.tool_selection import ToolSelectionResult
from engine.tests.fakes import make_step

PLAN_URL = "/api/engine/plans/"
TOKEN = "test-token"
ROSTER = (
    AgentDescriptor(
        agent_id="it_agent",
        name="IT & Engineering Agent",
        description="Handles engineering tasks",
    ),
)


def auth_headers(user_id="user-a", token=TOKEN):
    return {
        "HTTP_X_ENGINE_TOKEN": token,
        "HTTP_X_ENGINE_USER_ID": user_id,
    }


class FakeSelectionService:
    def __init__(self):
        self.calls = []

    def _result(self, agent_id, requested=None):
        return ToolSelectionResult(
            agent_id=agent_id,
            selected_toolkit_slugs=["github"],
            selected_tool_ids=["GITHUB_CREATE_AN_ISSUE"],
            unavailable_tool_ids=list(requested or []),
            missing_toolkits=[],
            selection_reason="fake_selection",
        )

    def select_tools_for_task(self, agent_id, task_text, **kwargs):
        self.calls.append(("task", agent_id, task_text, kwargs))
        return self._result(agent_id)

    def select_requested_tools(self, agent_id, requested, **kwargs):
        self.calls.append(("requested", agent_id, requested, kwargs))
        return self._result(agent_id, requested)


def make_planning_result():
    return PlanningResult(
        ok=True,
        status="planned",
        plan=Plan(
            needs_clarification=False,
            clarification_question=None,
            unsupported_parts=[],
            steps=[make_step()],
        ),
        attempts=1,
        errors=[],
    )


@override_settings(ENGINE_INTERNAL_TOKEN=TOKEN, DEBUG=False)
class PlanningApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def make_service(self, planner=None, selection=None):
        planner = planner or (lambda prompt, roster: make_planning_result())
        return PlanningService(
            planner=planner,
            roster_loader=lambda: list(ROSTER),
            selection_service=selection or FakeSelectionService(),
        )

    def test_plan_returns_agent_and_tool_selection(self):
        selection = FakeSelectionService()
        service = self.make_service(selection=selection)
        with patch("engine.api.planning.planning_service", service):
            response = self.client.post(
                PLAN_URL,
                data={"prompt": "Create a GitHub issue", "user_id": "user-a"},
                format="json",
                **auth_headers(),
            )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["ok"])
        self.assertEqual(response.data["status"], "planned")
        self.assertEqual(
            response.data["selected_agents"],
            [{"agent_id": "it_agent", "name": "IT & Engineering Agent"}],
        )
        self.assertEqual(
            response.data["selected_tool_ids"], ["GITHUB_CREATE_AN_ISSUE"]
        )
        self.assertEqual(
            response.data["selected_toolkit_slugs"], ["github"]
        )
        self.assertEqual(
            response.data["plan"]["steps"][0]["selected_tool_ids"],
            ["GITHUB_CREATE_AN_ISSUE"],
        )
        self.assertEqual(
            response.data["steps"][0]["selected_toolkit_slugs"], ["github"]
        )
        self.assertEqual(selection.calls[0][0], "task")

    def test_plan_prefers_preselected_step_tools(self):
        selection = FakeSelectionService()
        step = make_step(selected_tool_ids=["GITHUB_CREATE_AN_ISSUE"])
        result = make_planning_result()
        result.plan.steps = [step]
        service = self.make_service(
            planner=lambda prompt, roster: result,
            selection=selection,
        )

        with patch("engine.api.planning.planning_service", service):
            response = self.client.post(
                PLAN_URL,
                data={"prompt": "Create a GitHub issue"},
                format="json",
                **auth_headers(),
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(selection.calls[0][0], "requested")

    def test_planner_failure_returns_422(self):
        def failing_planner(prompt, roster):
            raise RuntimeError("planner unavailable")

        service = self.make_service(planner=failing_planner)
        with patch("engine.api.planning.planning_service", service):
            response = self.client.post(
                PLAN_URL,
                data={"prompt": "Create a GitHub issue"},
                format="json",
                **auth_headers(),
            )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.data["status"], "failed")
        self.assertIn("planner_error:RuntimeError", response.data["errors"])

    def test_missing_or_invalid_auth_is_rejected(self):
        service = self.make_service()
        with patch("engine.api.planning.planning_service", service):
            no_headers = self.client.post(
                PLAN_URL, data={"prompt": "test"}, format="json"
            )
            bad_token = self.client.post(
                PLAN_URL,
                data={"prompt": "test"},
                format="json",
                **auth_headers(token="wrong"),
            )

        for response in (no_headers, bad_token):
            self.assertIn(response.status_code, (401, 403))

    def test_missing_prompt_is_400(self):
        service = self.make_service()
        with patch("engine.api.planning.planning_service", service):
            response = self.client.post(
                PLAN_URL, data={"prompt": "  "}, format="json", **auth_headers()
            )
        self.assertEqual(response.status_code, 400)

    def test_body_user_must_match_authenticated_user(self):
        service = self.make_service()
        with patch("engine.api.planning.planning_service", service):
            response = self.client.post(
                PLAN_URL,
                data={"prompt": "test", "user_id": "user-b"},
                format="json",
                **auth_headers(user_id="user-a"),
            )
        self.assertEqual(response.status_code, 403)

    def test_invalid_max_tools_is_400(self):
        service = self.make_service()
        for value in (0, -1, True, "12"):
            with self.subTest(value=value):
                with patch("engine.api.planning.planning_service", service):
                    response = self.client.post(
                        PLAN_URL,
                        data={"prompt": "test", "max_tools": value},
                        format="json",
                        **auth_headers(),
                    )
                self.assertEqual(response.status_code, 400)

    def test_legacy_orchestrate_route_is_still_available(self):
        match = resolve("/api/orchestrate/")
        self.assertEqual(match.func.__module__, "core.views")
        self.assertIn("post", match.func.cls.http_method_names)
