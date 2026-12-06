"""Agentic browsing: safety rules, the agent loop, runs API and plan routing.

The agent loop runs against a fake page so these tests need no browser.
"""

import threading
from contextlib import contextmanager
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from engine.browser.agent import BrowserAgent
from engine.browser.runner import BrowserRunRegistry, run_browser_step, run_browser_task
from engine.browser.safety import (
    BrowserSafetyError,
    check_click,
    check_type,
    normalize_url,
)
from engine.graph.schemas import PlanStep, StepResult
from engine.services.plan_runs import run_step_with_routing


class SafetyTests(SimpleTestCase):
    def test_bare_domain_gets_https(self):
        with patch("engine.browser.safety._is_private_host", return_value=False):
            self.assertEqual(normalize_url("example.com"), "https://example.com")

    def test_non_web_schemes_are_blocked(self):
        for url in ("file:///etc/passwd", "javascript:alert(1)", "chrome://settings"):
            with self.assertRaises(BrowserSafetyError):
                normalize_url(url)

    def test_private_hosts_are_blocked(self):
        for url in ("http://127.0.0.1:8000", "http://localhost", "http://192.168.1.1", "http://169.254.169.254/latest"):
            with self.assertRaises(BrowserSafetyError):
                normalize_url(url)

    def test_purchase_and_delete_buttons_are_blocked(self):
        for label in ("Buy now", "Place your order", "Pay now", "Delete account", "Proceed to checkout"):
            with self.assertRaises(BrowserSafetyError):
                check_click({"text": label})
        check_click({"text": "Add to wishlist"})  # allowed

    def test_password_and_card_fields_are_blocked(self):
        with self.assertRaises(BrowserSafetyError):
            check_type({"type": "password"})
        with self.assertRaises(BrowserSafetyError):
            check_type({"name": "cardNumber", "type": "text"})
        with self.assertRaises(BrowserSafetyError):
            check_type({"placeholder": "Enter one-time code"})
        check_type({"type": "search", "placeholder": "Search products"})  # allowed


class FakeLocator:
    def __init__(self, page, element_id):
        self.page, self.element_id = page, element_id

    def click(self, timeout=None):
        self.page.actions.append(("click", self.element_id))
        self.page.url = self.page.links.get(self.element_id, self.page.url)

    def fill(self, value, timeout=None):
        self.page.actions.append(("fill", self.element_id, value))

    def press(self, key, timeout=None):
        self.page.actions.append(("press", self.element_id, key))

    def select_option(self, label=None, timeout=None):
        self.page.actions.append(("select", self.element_id, label))

    @property
    def first(self):
        return self


class FakeMouse:
    def __init__(self, page):
        self.page = page

    def wheel(self, dx, dy):
        self.page.actions.append(("scroll", dy))


class FakePage:
    """Minimal stand-in for a Playwright page."""

    def __init__(self, elements, links=None, text="Welcome"):
        self.url = "about:blank"
        self.elements = elements
        self.links = links or {}
        self.text = text
        self.actions = []
        self.mouse = FakeMouse(self)

    def goto(self, url, **_):
        self.actions.append(("goto", url))
        self.url = url

    def evaluate(self, script, *args):
        if "data-automa-id" in script:
            return [dict(e) for e in self.elements]
        if "innerText" in script:
            return self.text
        return {"y": 0, "h": 1000, "vh": 800}

    def title(self):
        return "Fake"

    def screenshot(self, **_):
        return b"\xff\xd8jpeg"

    def wait_for_load_state(self, *_, **__):
        pass

    def wait_for_timeout(self, *_):
        pass

    def go_back(self, **_):
        self.actions.append(("back",))

    def locator(self, selector):
        element_id = int(selector.split('"')[1])
        return FakeLocator(self, element_id)


class ScriptedLLM:
    def __init__(self, decisions):
        self.decisions = list(decisions)
        self.prompts = []

    def invoke(self, messages):
        content = messages[1].content
        self.prompts.append(content[0]["text"] if isinstance(content, list) else content)
        return self.decisions.pop(0)


def element(eid, tag="button", **extra):
    return {"id": eid, "tag": tag, "in_view": True, **extra}


PUBLIC = patch("engine.browser.safety._is_private_host", return_value=False)


class BrowserAgentLoopTests(SimpleTestCase):
    def setUp(self):
        PUBLIC.start()
        self.addCleanup(PUBLIC.stop)

    def test_search_click_and_answer(self):
        page = FakePage(
            [element(1, "input", type="search", placeholder="Search"), element(2, "a", text="Lamp", href="https://shop.test/lamp")],
            links={2: "https://shop.test/lamp"},
            text="Lamp costs $49",
        )
        llm = ScriptedLLM([
            {"action": "type", "element_id": 1, "text": "lamp", "submit": True},
            {"action": "click", "element_id": 2},
            {"action": "done", "final_answer": "The lamp costs $49."},
        ])
        events = []
        final = BrowserAgent(page, llm, emit=events.append).run("Find lamp price", start_url="https://shop.test")

        self.assertEqual(final["status"], "success")
        self.assertEqual(final["final_answer"], "The lamp costs $49.")
        self.assertIn(("fill", 1, "lamp"), page.actions)
        self.assertIn(("press", 1, "Enter"), page.actions)
        self.assertIn(("click", 2), page.actions)
        self.assertIn("[2] <a> Lamp", llm.prompts[1])
        self.assertTrue(any(e["type"] == "screenshot" for e in events))

    def test_blocked_click_is_not_performed_and_reported_to_the_model(self):
        page = FakePage([element(1, text="Buy now")])
        llm = ScriptedLLM([
            {"action": "click", "element_id": 1},
            {"action": "fail", "final_answer": "Buying needs a person."},
        ])
        final = BrowserAgent(page, llm).run("buy it", start_url="https://shop.test")

        self.assertNotIn(("click", 1), page.actions)
        self.assertIn("BLOCKED", llm.prompts[1])
        self.assertEqual(final["status"], "failed")

    def test_unknown_element_is_reported_not_crashing(self):
        page = FakePage([element(1, text="Next")])
        llm = ScriptedLLM([
            {"action": "click", "element_id": 99},
            {"action": "done", "final_answer": "ok"},
        ])
        final = BrowserAgent(page, llm).run("x", start_url="https://shop.test")
        self.assertEqual(final["status"], "success")
        self.assertIn("element 99 is not on the current page list", llm.prompts[1])

    def test_step_limit_stops_the_loop(self):
        page = FakePage([element(1, text="Next")])
        llm = ScriptedLLM([{"action": "scroll", "text": "down"}] * 5)
        final = BrowserAgent(page, llm, max_steps=3).run("x", start_url="https://shop.test")
        self.assertEqual(final["status"], "failed")
        self.assertIn("step limit", final["error"])
        self.assertEqual(len(llm.prompts), 3)

    def test_stop_event_ends_the_run(self):
        stop = threading.Event()
        stop.set()
        final = BrowserAgent(FakePage([]), ScriptedLLM([]), stop_event=stop).run("x", start_url="https://shop.test")
        self.assertEqual(final["status"], "stopped")


def fake_page_factory(page):
    @contextmanager
    def factory():
        yield page

    return factory


class RunnerTests(SimpleTestCase):
    def setUp(self):
        PUBLIC.start()
        self.addCleanup(PUBLIC.stop)

    def test_run_browser_task_returns_final_url(self):
        page = FakePage([])
        final = run_browser_task(
            "x",
            start_url="https://site.test",
            llm=ScriptedLLM([{"action": "done", "final_answer": "found it"}]),
            page_factory=fake_page_factory(page),
        )
        self.assertEqual(final["status"], "success")
        self.assertEqual(final["current_url"], "https://site.test")

    def test_registry_runs_in_background_and_is_user_scoped(self):
        def runner(task, start_url=None, emit=None, stop_event=None):
            emit({"type": "log", "kind": "action", "message": "did it", "url": "https://a.test", "step": 1})
            emit({"type": "screenshot", "data": "abc"})
            return {"status": "success", "final_answer": "answer", "steps": 1, "current_url": "https://a.test"}

        registry = BrowserRunRegistry(runner=runner, start_thread=False)
        run = registry.start("alice", "do it", "a.test")
        registry._execute(run)

        self.assertEqual(registry.get("alice", run.run_id).status, "success")
        self.assertEqual(run.screenshot, "abc")
        self.assertEqual(run.log[0]["message"], "did it")
        self.assertIsNone(registry.get("bob", run.run_id))

    def test_one_active_run_per_user(self):
        registry = BrowserRunRegistry(runner=lambda *a, **k: {}, start_thread=False)
        registry.start("alice", "first")
        with self.assertRaises(Exception):
            registry.start("alice", "second")


def browser_step():
    return PlanStep(
        id="step_1",
        agent_id="browser_agent",
        instruction="Find the lamp price on shop.test",
        depends_on=[],
        success_criteria=["price found"],
    )


class PlanRoutingTests(SimpleTestCase):
    def test_browser_steps_go_to_the_browser_agent(self):
        captured = {}

        def runner(task, context=""):
            captured["task"], captured["context"] = task, context
            return {"status": "success", "final_answer": "Lamp is $49", "current_url": "https://shop.test/lamp"}

        result = run_browser_step(
            step=browser_step(),
            user_id="u",
            dependency_results={"step_0": StepResult(step_id="step_0", agent_id="it_agent", status="success", output="earlier data")},
            runner=runner,
        )
        self.assertEqual(result.status, "success")
        self.assertEqual(result.output, "Lamp is $49")
        self.assertEqual(result.data["final_url"], "https://shop.test/lamp")
        self.assertIn("price found", captured["task"])
        self.assertIn("earlier data", captured["context"])

    def test_failed_browsing_is_a_failed_step(self):
        result = run_browser_step(
            step=browser_step(), user_id="u",
            runner=lambda task, context="": {"status": "failed", "error": "needs login"},
        )
        self.assertEqual(result.status, "failed")
        self.assertIn("needs login", result.error)

    def test_router_only_diverts_browser_agent(self):
        with patch("engine.browser.runner.run_browser_step", return_value="browser") as browser, \
             patch("engine.services.plan_runs.run_worker_step", return_value="worker") as worker:
            self.assertEqual(run_step_with_routing(step=browser_step()), "browser")
            other = browser_step().model_copy(update={"agent_id": "it_agent"})
            self.assertEqual(run_step_with_routing(step=other), "worker")
        browser.assert_called_once()
        worker.assert_called_once()


TOKEN = "test-token"
HEADERS = {"HTTP_X_ENGINE_TOKEN": TOKEN, "HTTP_X_ENGINE_USER_ID": "alice"}


@override_settings(ENGINE_INTERNAL_TOKEN=TOKEN, DEBUG=False)
class BrowserApiTests(TestCase):
    def setUp(self):
        self.registry = BrowserRunRegistry(
            runner=lambda *a, **k: {"status": "success", "final_answer": "ok"},
            start_thread=False,
        )
        patcher = patch("engine.api.browser.browser_runs", self.registry)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = APIClient()

    def test_requires_auth(self):
        self.assertIn(self.client.post("/api/engine/browser-runs/", {"task": "x"}, format="json").status_code, (401, 403))

    def test_start_get_and_stop(self):
        response = self.client.post("/api/engine/browser-runs/", {"task": "find it"}, format="json", **HEADERS)
        self.assertEqual(response.status_code, 201)
        run_id = response.data["run_id"]
        self.assertEqual(self.client.get(f"/api/engine/browser-runs/{run_id}/", **HEADERS).data["status"], "queued")
        self.assertEqual(self.client.post(f"/api/engine/browser-runs/{run_id}/stop/", **HEADERS).status_code, 200)
        self.assertEqual(
            self.client.get(f"/api/engine/browser-runs/{run_id}/", HTTP_X_ENGINE_TOKEN=TOKEN, HTTP_X_ENGINE_USER_ID="bob").status_code,
            404,
        )

    def test_blocked_start_url_is_400(self):
        response = self.client.post(
            "/api/engine/browser-runs/", {"task": "x", "start_url": "http://127.0.0.1"}, format="json", **HEADERS
        )
        self.assertEqual(response.status_code, 400)

    def test_second_concurrent_run_is_429(self):
        self.client.post("/api/engine/browser-runs/", {"task": "a"}, format="json", **HEADERS)
        response = self.client.post("/api/engine/browser-runs/", {"task": "b"}, format="json", **HEADERS)
        self.assertEqual(response.status_code, 429)
