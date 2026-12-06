"""Browser sessions, background runs and the plan-step adapter.

Playwright's sync API runs in a dedicated thread per run (it must not share
a thread with an asyncio loop, and this keeps Windows + new Python versions
working). Run state lives in memory, like plan runs: the dashboard polls it.
"""

import os
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional

from engine.browser.agent import BrowserAgent, build_browser_llm
from engine.browser.safety import BrowserSafetyError, normalize_url

MAX_LOG_ENTRIES = 200
FINISHED_RUN_TTL_SECONDS = 60 * 60
_slots = threading.BoundedSemaphore(int(os.getenv("BROWSER_MAX_CONCURRENT", "2")))


class BrowserBusyError(RuntimeError):
    """All browser slots are in use."""


@contextmanager
def browser_page(viewport: Optional[Dict[str, int]] = None) -> Iterator[Any]:
    """Launch Chromium and yield a fresh page; always closes the browser."""

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # pragma: no cover - depends on install
        raise RuntimeError(
            "Playwright is not installed. In backend/, run: pip install playwright "
            "&& python -m playwright install chromium"
        ) from exc

    headless = os.getenv("BROWSER_HEADLESS", "true").lower() not in {"0", "false", "no"}
    launch: Dict[str, Any] = {
        "headless": headless,
        "args": ["--no-sandbox", "--disable-dev-shm-usage"],
    }
    executable = os.getenv("BROWSER_EXECUTABLE_PATH", "").strip()
    if executable:
        launch["executable_path"] = executable
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**launch)
        try:
            context = browser.new_context(
                viewport=viewport or {"width": 1280, "height": 800},
                accept_downloads=False,
                java_script_enabled=True,
            )
            page = context.new_page()
            # Pop-up windows/tabs are closed so the agent stays in the one
            # tab the dashboard is watching.
            context.on(
                "page", lambda popup: popup.close() if popup is not page else None
            )
            page.set_default_timeout(15000)
            yield page
        finally:
            try:
                browser.close()
            except Exception:
                pass


@dataclass
class BrowserRun:
    run_id: str
    user_id: str
    task: str
    start_url: Optional[str]
    status: str = "queued"  # queued | running | success | failed | stopped
    final_answer: Optional[str] = None
    error: Optional[str] = None
    current_url: str = ""
    steps: int = 0
    log: List[Dict[str, Any]] = field(default_factory=list)
    screenshot: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    finished_at: Optional[float] = None
    stop_event: threading.Event = field(default_factory=threading.Event)

    def to_dict(self, include_screenshot: bool = True) -> Dict[str, Any]:
        return {
            "run_id": self.run_id,
            "task": self.task,
            "start_url": self.start_url,
            "status": self.status,
            "final_answer": self.final_answer,
            "error": self.error,
            "current_url": self.current_url,
            "steps": self.steps,
            "log": list(self.log),
            "screenshot": self.screenshot if include_screenshot else None,
            "created_at": self.created_at,
            "finished_at": self.finished_at,
        }


def run_browser_task(
    task: str,
    *,
    start_url: Optional[str] = None,
    context: str = "",
    emit: Optional[Callable[[Dict[str, Any]], None]] = None,
    stop_event: Optional[threading.Event] = None,
    llm: Any = None,
    page_factory: Callable[[], Any] = browser_page,
    max_steps: Optional[int] = None,
) -> Dict[str, Any]:
    """Run one task to completion (blocking). Returns the final agent state."""

    if not _slots.acquire(blocking=False):
        raise BrowserBusyError(
            "All browser slots are busy; wait for a running browser task to finish."
        )
    try:
        llm = llm or build_browser_llm()
        with page_factory() as page:
            agent = BrowserAgent(
                page, llm, emit=emit, stop_event=stop_event, max_steps=max_steps
            )
            final = agent.run(task, start_url=start_url, context=context)
            final["current_url"] = page.url
            return dict(final)
    finally:
        _slots.release()


class BrowserRunRegistry:
    """In-memory registry of background browser runs, scoped per user."""

    def __init__(
        self,
        runner: Callable[..., Dict[str, Any]] = run_browser_task,
        start_thread: bool = True,
    ) -> None:
        self._runs: Dict[str, BrowserRun] = {}
        self._lock = threading.Lock()
        self._runner = runner
        self._start_thread = start_thread

    def _prune(self) -> None:
        cutoff = time.time() - FINISHED_RUN_TTL_SECONDS
        for run_id in [
            run_id
            for run_id, run in self._runs.items()
            if run.finished_at and run.finished_at < cutoff
        ]:
            self._runs.pop(run_id, None)

    def start(self, user_id: str, task: str, start_url: Optional[str] = None) -> BrowserRun:
        task = (task or "").strip()
        if not task:
            raise ValueError("task is required")
        if len(task) > 2000:
            raise ValueError("task is too long (max 2000 characters)")
        if start_url:
            start_url = normalize_url(start_url)  # raises BrowserSafetyError
        run = BrowserRun(
            run_id=uuid.uuid4().hex, user_id=user_id, task=task, start_url=start_url
        )
        with self._lock:
            self._prune()
            active = [
                r for r in self._runs.values()
                if r.user_id == user_id and r.status in {"queued", "running"}
            ]
            if active:
                raise BrowserBusyError(
                    "You already have a browser task running. Stop it or wait for it to finish."
                )
            self._runs[run.run_id] = run
        if self._start_thread:
            threading.Thread(target=self._execute, args=(run,), daemon=True).start()
        return run

    def _emit_for(self, run: BrowserRun) -> Callable[[Dict[str, Any]], None]:
        def emit(event: Dict[str, Any]) -> None:
            with self._lock:
                if event.get("type") == "screenshot":
                    run.screenshot = event.get("data")
                    return
                entry = {k: v for k, v in event.items() if k != "type"}
                entry["at"] = time.time()
                run.log.append(entry)
                if len(run.log) > MAX_LOG_ENTRIES:
                    del run.log[: len(run.log) - MAX_LOG_ENTRIES]
                if entry.get("url"):
                    run.current_url = entry["url"]
                if entry.get("step"):
                    run.steps = entry["step"]

        return emit

    def _execute(self, run: BrowserRun) -> None:
        with self._lock:
            run.status = "running"
        try:
            final = self._runner(
                run.task,
                start_url=run.start_url,
                emit=self._emit_for(run),
                stop_event=run.stop_event,
            )
            status = final.get("status") or "failed"
            with self._lock:
                run.status = "stopped" if run.stop_event.is_set() and status != "success" else status
                run.final_answer = final.get("final_answer")
                run.error = final.get("error") if run.status != "success" else None
                run.steps = int(final.get("steps") or run.steps)
                run.current_url = final.get("current_url") or run.current_url
        except (BrowserBusyError, BrowserSafetyError) as exc:
            with self._lock:
                run.status, run.error = "failed", str(exc)
        except Exception as exc:
            with self._lock:
                run.status = "failed"
                run.error = f"{type(exc).__name__}: {str(exc).splitlines()[0][:300] if str(exc) else ''}"
        finally:
            with self._lock:
                run.finished_at = time.time()

    def get(self, user_id: str, run_id: str) -> Optional[BrowserRun]:
        with self._lock:
            run = self._runs.get(run_id)
            return run if run and run.user_id == user_id else None

    def stop(self, user_id: str, run_id: str) -> Optional[BrowserRun]:
        run = self.get(user_id, run_id)
        if run is not None:
            run.stop_event.set()
        return run

    def list_for(self, user_id: str) -> List[BrowserRun]:
        with self._lock:
            return sorted(
                (r for r in self._runs.values() if r.user_id == user_id),
                key=lambda r: r.created_at,
                reverse=True,
            )


browser_runs = BrowserRunRegistry()


def _dependency_context(dependency_results: Optional[Mapping[str, Any]]) -> str:
    parts = []
    for step_id, result in (dependency_results or {}).items():
        output = getattr(result, "output", "") or ""
        if output:
            parts.append(f"{step_id}: {output[:2000]}")
    return "\n".join(parts)


def run_browser_step(
    *,
    step: Any,
    user_id: str,
    dependency_results: Optional[Mapping[str, Any]] = None,
    feedback: Optional[str] = None,
    runner: Callable[..., Dict[str, Any]] = run_browser_task,
    **_: Any,
) -> Any:
    """Execute a PlanStep routed to ``browser_agent`` and return a StepResult."""

    from engine.graph.schemas import StepResult

    context = _dependency_context(dependency_results)
    if feedback:
        context = (context + "\n" if context else "") + f"Reviewer feedback on the last attempt: {feedback}"
    task = step.instruction
    if step.success_criteria:
        task += "\nSuccess criteria: " + "; ".join(step.success_criteria)
    try:
        final = runner(task, context=context)
    except Exception as exc:
        return StepResult(
            step_id=step.id,
            agent_id=step.agent_id,
            status="failed",
            error=f"browser_error:{type(exc).__name__}: {str(exc)[:300]}",
        )
    answer = (final.get("final_answer") or "").strip()
    if final.get("status") == "success":
        return StepResult(
            step_id=step.id,
            agent_id=step.agent_id,
            status="success",
            output=answer[:2000],
            data={"answer": answer[:2000], "result": answer[:2000], "final_url": final.get("current_url", "")},
        )
    return StepResult(
        step_id=step.id,
        agent_id=step.agent_id,
        status="failed",
        output=answer[:2000],
        error=f"browser_failed:{(final.get('error') or 'unknown')[:300]}",
    )
