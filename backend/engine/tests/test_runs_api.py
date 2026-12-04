import json
import threading
import time
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import resolve
from rest_framework.test import APIClient

from engine.gateway.fakes import FakeGateway
from engine.gateway.registry import ToolDefinition
from engine.graph.schemas import StepResult
from engine.services.runs import RunService
from engine.tests.fakes import make_step
from engine.worker.profile import AgentProfile

LIST_URL = "/api/engine/runs/"
TOKEN = "test-token"
TOOL_ID = "JIRA_CREATE_ISSUE"


def profile():
    return AgentProfile(
        agent_id="it_agent",
        name="IT & Engineering Agent",
        description="Handles engineering tasks",
        system_prompt="Be concise",
        model="gemini-3.5-flash-lite",
        tool_ids=(TOOL_ID,),
        risk_overrides={},
    )


def jira_tool():
    return ToolDefinition(
        tool_id=TOOL_ID,
        toolkit="jira",
        name="Create issue",
        description="Create a Jira issue",
        input_schema={"type": "object", "required": ["summary"]},
    )


def payload(user_id="user-a"):
    return {
        "session_id": "session-1",
        "user_id": user_id,
        "step": make_step().model_dump(mode="json"),
    }


def auth_headers(user_id="user-a", token=TOKEN):
    return {
        "HTTP_X_ENGINE_TOKEN": token,
        "HTTP_X_ENGINE_USER_ID": user_id,
    }


@override_settings(ENGINE_INTERNAL_TOKEN=TOKEN, DEBUG=False)
class EngineRunsApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def make_service(self, worker_runner, gateway=None):
        service = RunService(
            worker_runner=worker_runner,
            gateway_factory=lambda: gateway or FakeGateway(tools=[jira_tool()]),
            llm_factory=lambda: None,
            profile_loader=lambda _: profile(),
            max_workers=2,
        )
        self.addCleanup(service.shutdown)
        return service

    def poll(self, run_id, status, timeout=3.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            response = self.client.get(
                f"{LIST_URL}{run_id}/", format="json", **auth_headers()
            )
            self.assertEqual(response.status_code, 200)
            if response.data["status"] == status:
                return response
            time.sleep(0.01)
        self.fail(f"run {run_id} never reached {status}")

    def test_post_returns_before_delayed_worker_completes(self):
        started = threading.Event()
        release = threading.Event()

        def slow_worker(**kwargs):
            started.set()
            release.wait(timeout=2)
            return StepResult(step_id="step-1", agent_id="it_agent", status="success")

        service = self.make_service(slow_worker)
        with patch(
            "engine.api.runs.run_service", service
        ):
            response = self.client.post(
                LIST_URL, data=payload(), format="json", **auth_headers()
            )

        self.assertEqual(response.status_code, 202)
        self.assertIn(response.data["status"], ("queued", "running"))
        self.assertTrue(response.data["run_id"])
        self.assertFalse(release.is_set())
        self.assertTrue(started.wait(timeout=1))

        with patch(
            "engine.api.runs.run_service", service
        ):
            release.set()
            final = self.poll(response.data["run_id"], "completed")
        self.assertEqual(final.data["result"]["status"], "success")

    def test_get_transitions_through_run_statuses(self):
        started = threading.Event()
        release = threading.Event()

        def slow_worker(**kwargs):
            started.set()
            release.wait(timeout=2)
            return StepResult(step_id="step-1", agent_id="it_agent", status="success")

        service = self.make_service(slow_worker)
        with patch(
            "engine.api.runs.run_service", service
        ):
            created = self.client.post(
                LIST_URL, data=payload(), format="json", **auth_headers()
            )
            self.assertTrue(started.wait(timeout=1))
            running = self.client.get(
                f"{LIST_URL}{created.data['run_id']}/",
                format="json",
                **auth_headers(),
            )
            release.set()
            done = self.poll(created.data["run_id"], "completed")

        self.assertEqual(running.data["status"], "running")
        self.assertEqual(done.data["status"], "completed")

    def test_successful_result_is_redacted(self):
        result = StepResult(
            step_id="step-1",
            agent_id="it_agent",
            status="success",
            output="api_key=SUPER_SECRET issue=KEY-1",
        )
        service = self.make_service(lambda **kwargs: result)
        with patch(
            "engine.api.runs.run_service", service
        ):
            created = self.client.post(
                LIST_URL, data=payload(), format="json", **auth_headers()
            )
            done = self.poll(created.data["run_id"], "completed")
        self.assertNotIn("SUPER_SECRET", json.dumps(done.data))
        self.assertIn("KEY-1", done.data["result"]["output"])

    def test_worker_failure_appears_as_failed_run(self):
        def failing(**kwargs):
            raise RuntimeError("worker failed")

        service = self.make_service(failing)
        with patch(
            "engine.api.runs.run_service", service
        ):
            created = self.client.post(
                LIST_URL, data=payload(), format="json", **auth_headers()
            )
            failed = self.poll(created.data["run_id"], "failed")
        self.assertIsNone(failed.data["result"])
        self.assertIn("worker failed", failed.data["error"])

    def test_missing_invalid_internal_auth_is_rejected(self):
        service = self.make_service(lambda **kwargs: None)
        with patch(
            "engine.api.runs.run_service", service
        ):
            no_headers = self.client.post(LIST_URL, data=payload(), format="json")
            bad_token = self.client.post(
                LIST_URL, data=payload(), format="json", **auth_headers(token="wrong")
            )
            no_user = self.client.post(
                LIST_URL,
                data=payload(),
                format="json",
                **{"HTTP_X_ENGINE_TOKEN": TOKEN},
            )
        for response in (no_headers, bad_token, no_user):
            self.assertIn(response.status_code, (401, 403))

    def test_body_user_id_must_match_authenticated_user(self):
        service = self.make_service(lambda **kwargs: None)
        with patch(
            "engine.api.runs.run_service", service
        ):
            response = self.client.post(
                LIST_URL,
                data=payload(user_id="user-b"),
                format="json",
                **auth_headers(user_id="user-a"),
            )
        self.assertEqual(response.status_code, 403)

    def test_invalid_step_is_rejected_with_400(self):
        service = self.make_service(lambda **kwargs: None)
        bad_payload = payload()
        bad_payload["step"] = {"id": "step-1"}
        with patch(
            "engine.api.runs.run_service", service
        ):
            response = self.client.post(
                LIST_URL, data=bad_payload, format="json", **auth_headers()
            )
        self.assertEqual(response.status_code, 400)

    def test_unknown_run_is_404(self):
        service = self.make_service(lambda **kwargs: None)
        with patch(
            "engine.api.runs.run_service", service
        ):
            response = self.client.get(
                f"{LIST_URL}missing/", format="json", **auth_headers()
            )
        self.assertEqual(response.status_code, 404)

    def test_legacy_orchestrate_route_still_exists(self):
        self.assertIsNotNone(resolve("/api/orchestrate/"))
