import threading
import time
from unittest.mock import patch

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from engine.graph.schemas import AgentDescriptor, Plan, StepResult
from engine.services.plan_runs import PlanRunService
from engine.tests.fakes import make_step

LIST_URL = "/api/engine/plan-runs/"
TOKEN = "test-token"
ROSTER = (
    AgentDescriptor(
        agent_id="it_agent",
        name="IT & Engineering Agent",
        description="Handles engineering tasks",
    ),
)


def make_plan():
    return Plan(
        needs_clarification=False,
        clarification_question=None,
        unsupported_parts=[],
        steps=[make_step()],
    )


def payload(user_id="user-a"):
    return {
        "session_id": "session-1",
        "user_id": user_id,
        "plan": make_plan().model_dump(mode="json"),
    }


def auth_headers(user_id="user-a", token=TOKEN):
    return {
        "HTTP_X_ENGINE_TOKEN": token,
        "HTTP_X_ENGINE_USER_ID": user_id,
    }


@override_settings(ENGINE_INTERNAL_TOKEN=TOKEN, DEBUG=False)
class PlanRunsApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def make_service(self, worker_runner):
        service = PlanRunService(
            worker_runner=worker_runner,
            gateway_factory=lambda: None,
            llm_factory=lambda: None,
            profile_loader=lambda _: None,
            roster_loader=lambda: list(ROSTER),
            max_workers=2,
        )
        self.addCleanup(service.shutdown)
        return service

    def poll(self, plan_run_id, status="completed", timeout=3.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            response = self.client.get(
                f"{LIST_URL}{plan_run_id}/", format="json", **auth_headers()
            )
            self.assertEqual(response.status_code, 200)
            if response.data["status"] == status:
                return response
            time.sleep(0.01)
        self.fail(f"plan run {plan_run_id} never reached {status}")

    def test_post_returns_before_delayed_worker_completes(self):
        started = threading.Event()
        release = threading.Event()

        def slow_worker(**kwargs):
            started.set()
            release.wait(timeout=2)
            step = kwargs["step"]
            return StepResult(
                step_id=step.id,
                agent_id=step.agent_id,
                status="success",
                output="finished",
            )

        service = self.make_service(slow_worker)
        with patch("engine.api.plan_runs.plan_run_service", service):
            response = self.client.post(
                LIST_URL, data=payload(), format="json", **auth_headers()
            )
            self.assertEqual(response.status_code, 202)
            self.assertIn(response.data["status"], ("queued", "running"))
            self.assertTrue(started.wait(timeout=1))
            self.assertFalse(release.is_set())

            release.set()
            final = self.poll(response.data["plan_run_id"])

        self.assertEqual(final.data["status"], "completed")
        self.assertEqual(final.data["results"]["step-1"]["status"], "success")

    def test_missing_or_invalid_auth_is_rejected(self):
        service = self.make_service(lambda **kwargs: None)
        with patch("engine.api.plan_runs.plan_run_service", service):
            no_headers = self.client.post(LIST_URL, data=payload(), format="json")
            bad_token = self.client.post(
                LIST_URL, data=payload(), format="json", **auth_headers(token="wrong")
            )
        for response in (no_headers, bad_token):
            self.assertIn(response.status_code, (401, 403))

    def test_invalid_plan_is_rejected_with_400(self):
        service = self.make_service(lambda **kwargs: None)
        bad = payload()
        bad["plan"] = {"steps": []}
        with patch("engine.api.plan_runs.plan_run_service", service):
            response = self.client.post(
                LIST_URL, data=bad, format="json", **auth_headers()
            )
        self.assertEqual(response.status_code, 400)

    def test_unknown_plan_run_is_404(self):
        service = self.make_service(lambda **kwargs: None)
        with patch("engine.api.plan_runs.plan_run_service", service):
            response = self.client.get(
                f"{LIST_URL}missing/", format="json", **auth_headers()
            )
        self.assertEqual(response.status_code, 404)

    def test_body_user_id_must_match_authenticated_user(self):
        service = self.make_service(lambda **kwargs: None)
        with patch("engine.api.plan_runs.plan_run_service", service):
            response = self.client.post(
                LIST_URL,
                data=payload(user_id="user-b"),
                format="json",
                **auth_headers(user_id="user-a"),
            )
        self.assertEqual(response.status_code, 403)

    def test_failed_engine_run_is_reported(self):
        service = self.make_service(lambda **kwargs: None)
        with patch("engine.api.plan_runs.plan_run_service", service), patch(
            "engine.services.plan_runs.dispatch_next",
            side_effect=RuntimeError("dispatch boom"),
        ):
            response = self.client.post(
                LIST_URL, data=payload(), format="json", **auth_headers()
            )
            self.assertEqual(response.status_code, 202)
            final = self.poll(response.data["plan_run_id"], status="failed")

        self.assertEqual(final.data["status"], "failed")
        self.assertIn("dispatch_error:RuntimeError", final.data["error"])
        self.assertIsNotNone(final.data["final_answer"])

    def test_selected_tools_are_visible_in_plan_and_result(self):
        selected_step = make_step(
            selected_tool_ids=["GITHUB_CREATE_AN_ISSUE"],
            selected_toolkit_slugs=["github"],
        )
        selected_plan = Plan(
            needs_clarification=False,
            clarification_question=None,
            unsupported_parts=[],
            steps=[selected_step],
        )
        request_payload = payload()
        request_payload["plan"] = selected_plan.model_dump(mode="json")

        def selecting_worker(**kwargs):
            step = kwargs["step"]
            return StepResult(
                step_id=step.id,
                agent_id=step.agent_id,
                status="success",
                output="issue created",
                selected_tool_ids=list(step.selected_tool_ids),
                selected_toolkit_slugs=list(step.selected_toolkit_slugs),
            )

        service = self.make_service(selecting_worker)
        with patch("engine.api.plan_runs.plan_run_service", service):
            response = self.client.post(
                LIST_URL,
                data=request_payload,
                format="json",
                **auth_headers(),
            )
            final = self.poll(response.data["plan_run_id"])

        self.assertEqual(
            final.data["plan"]["steps"][0]["selected_tool_ids"],
            ["GITHUB_CREATE_AN_ISSUE"],
        )
        self.assertEqual(
            final.data["results"]["step-1"]["selected_tool_ids"],
            ["GITHUB_CREATE_AN_ISSUE"],
        )
        self.assertEqual(
            final.data["results"]["step-1"]["selected_toolkit_slugs"],
            ["github"],
        )
