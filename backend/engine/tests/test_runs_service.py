import json
import os
import threading
import time
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase

from engine.gateway.client import ToolExecutionResult
from engine.gateway.fakes import FakeGateway
from engine.gateway.registry import ToolDefinition
from engine.graph.schemas import StepResult
from engine.services.runs import RunService
from engine.tests.fakes import FakeDecisionLLM, make_step, tool_call
from engine.worker.profile import AgentProfile
from engine.worker.subgraph import run_worker_step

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
        input_schema={
            "type": "object",
            "required": ["summary"],
            "properties": {"summary": {"type": "string"}},
        },
    )


class RunServiceTests(SimpleTestCase):
    def make_service(self, worker_runner=None, gateway=None, llm=None):
        service = RunService(
            worker_runner=worker_runner or run_worker_step,
            gateway_factory=lambda: gateway or FakeGateway(tools=[jira_tool()]),
            llm_factory=lambda: llm or FakeDecisionLLM([]),
            profile_loader=lambda _: profile(),
            max_workers=2,
        )
        self.addCleanup(service.shutdown)
        return service

    def wait_for_status(self, service, run_id, status, timeout=3.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            snapshot = service.get_run(run_id)
            if snapshot["status"] == status:
                return snapshot
            time.sleep(0.01)
        self.fail(f"run {run_id} never reached {status}")

    def test_post_returns_before_delayed_worker_completes(self):
        started = threading.Event()
        release = threading.Event()
        worker_threads = []

        def slow_worker(**kwargs):
            worker_threads.append(threading.current_thread())
            started.set()
            release.wait(timeout=2)
            return StepResult(step_id="step-1", agent_id="it_agent", status="success")

        service = self.make_service(worker_runner=slow_worker)
        snapshot = service.create_run(
            session_id="session-1", user_id="user-a", step=make_step()
        )

        self.assertIn(snapshot["status"], ("queued", "running"))
        self.assertTrue(started.wait(timeout=1))
        self.assertFalse(release.is_set())
        self.assertNotIn(threading.current_thread(), worker_threads)

        release.set()
        final = self.wait_for_status(service, snapshot["run_id"], "completed")
        self.assertEqual(final["result"]["status"], "success")

    def test_status_transitions_through_running_to_completed(self):
        started = threading.Event()
        release = threading.Event()

        def slow_worker(**kwargs):
            started.set()
            release.wait(timeout=2)
            return StepResult(step_id="step-1", agent_id="it_agent", status="success")

        service = self.make_service(worker_runner=slow_worker)
        initial = service.create_run(
            session_id="session-1", user_id="user-a", step=make_step()
        )
        observed = [initial["status"]]

        self.assertTrue(started.wait(timeout=1))
        observed.append(service.get_run(initial["run_id"])["status"])
        release.set()
        final = self.wait_for_status(service, initial["run_id"], "completed")
        observed.append(final["status"])

        self.assertIn("running", observed)
        self.assertEqual(observed[-1], "completed")

    def test_successful_result_is_redacted(self):
        result = StepResult(
            step_id="step-1",
            agent_id="it_agent",
            status="success",
            output="api_key=SUPER_SECRET issue=KEY-1",
            tool_calls=[
                {
                    "tool_id": TOOL_ID,
                    "arguments": {"summary": "Hi"},
                    "result": {"api_key": "SUPER_SECRET", "id": "KEY-1"},
                    "error": None,
                    "success": True,
                }
            ],
        )
        service = self.make_service(worker_runner=lambda **kwargs: result)
        snapshot = service.create_run(
            session_id="session-1", user_id="user-a", step=make_step()
        )
        final = self.wait_for_status(service, snapshot["run_id"], "completed")
        serialized = json.dumps(final["result"])
        self.assertNotIn("SUPER_SECRET", serialized)
        self.assertIn("KEY-1", serialized)

    def test_worker_failure_becomes_failed_run(self):
        def failing(**kwargs):
            raise RuntimeError("worker exploded")

        service = self.make_service(worker_runner=failing)
        snapshot = service.create_run(
            session_id="session-1", user_id="user-a", step=make_step()
        )
        final = self.wait_for_status(service, snapshot["run_id"], "failed")
        self.assertIsNone(final["result"])
        self.assertIn("RuntimeError", final["error"])
        self.assertIn("worker exploded", final["error"])

    def test_user_id_passes_to_gateway(self):
        gateway = FakeGateway(
            tools=[jira_tool()],
            script=[ToolExecutionResult(tool_id=TOOL_ID, toolkit="jira", success=True, data={"id": "1"})],
        )
        llm = FakeDecisionLLM([tool_call(TOOL_ID, {"summary": "Hello"})])
        service = self.make_service(gateway=gateway, llm=llm)

        snapshot = service.create_run(
            session_id="session-1", user_id="user-a", step=make_step()
        )
        self.wait_for_status(service, snapshot["run_id"], "completed")
        self.assertEqual(gateway.calls[0]["user_id"], "user-a")

    def test_no_global_composio_user_id_in_new_engine_path(self):
        engine_root = Path(__file__).resolve().parents[1]
        for relative in (
            "services/runs.py",
            "services/plan_runs.py",
            "api/runs.py",
            "api/plan_runs.py",
            "worker/subgraph.py",
            "gateway/client.py",
        ):
            self.assertNotIn(
                "COMPOSIO_USER_ID",
                (engine_root / relative).read_text(encoding="utf-8"),
            )

        gateway = FakeGateway(
            tools=[jira_tool()],
            script=[ToolExecutionResult(tool_id=TOOL_ID, toolkit="jira", success=True, data={"id": "2"})],
        )
        llm = FakeDecisionLLM([tool_call(TOOL_ID, {"summary": "Hello"})])
        service = self.make_service(gateway=gateway, llm=llm)
        with patch.dict(os.environ, {"COMPOSIO_USER_ID": "global-user"}, clear=False):
            snapshot = service.create_run(
                session_id="session-1", user_id="user-a", step=make_step()
            )
            self.wait_for_status(service, snapshot["run_id"], "completed")
        self.assertEqual(gateway.calls[0]["user_id"], "user-a")

    def test_invalid_plan_step_is_rejected_before_enqueue(self):
        service = self.make_service()
        with self.assertRaises(ValueError):
            service.create_run(
                session_id="session-1",
                user_id="user-a",
                step={"id": "step-1"},
            )

    def test_unknown_run_returns_none(self):
        service = self.make_service()
        self.assertIsNone(service.get_run("missing-run"))
