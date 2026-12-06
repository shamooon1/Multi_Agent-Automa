"""Agentic browsing API (internal engine auth, per-user runs).

POST /api/engine/browser-runs/              {task, start_url?} -> 201 run
GET  /api/engine/browser-runs/              -> recent runs (no screenshots)
GET  /api/engine/browser-runs/<run_id>/     -> run with latest screenshot
POST /api/engine/browser-runs/<run_id>/stop/
"""

from typing import Any

from django.urls import path
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from engine.api.runs import InternalEngineAuthentication
from engine.browser.runner import BrowserBusyError, browser_runs
from engine.browser.safety import BrowserSafetyError


class BrowserRunListView(APIView):
    authentication_classes = [InternalEngineAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request: Any) -> Response:
        runs = browser_runs.list_for(request.user.user_id)[:20]
        return Response({"runs": [run.to_dict(include_screenshot=False) for run in runs]})

    def post(self, request: Any) -> Response:
        data = request.data if isinstance(request.data, dict) else {}
        try:
            run = browser_runs.start(
                request.user.user_id,
                str(data.get("task") or ""),
                (str(data.get("start_url") or "").strip() or None),
            )
        except BrowserBusyError as exc:
            return Response({"detail": str(exc)}, status=429)
        except (BrowserSafetyError, ValueError) as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response(run.to_dict(include_screenshot=False), status=201)


class BrowserRunDetailView(APIView):
    authentication_classes = [InternalEngineAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request: Any, run_id: str) -> Response:
        run = browser_runs.get(request.user.user_id, run_id)
        if run is None:
            return Response({"detail": "browser run not found"}, status=404)
        return Response(run.to_dict())


class BrowserRunStopView(APIView):
    authentication_classes = [InternalEngineAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request: Any, run_id: str) -> Response:
        run = browser_runs.stop(request.user.user_id, run_id)
        if run is None:
            return Response({"detail": "browser run not found"}, status=404)
        return Response({"run_id": run.run_id, "stopping": True})


urlpatterns = [
    path("browser-runs/", BrowserRunListView.as_view(), name="engine-browser-runs"),
    path("browser-runs/<str:run_id>/", BrowserRunDetailView.as_view(), name="engine-browser-run"),
    path("browser-runs/<str:run_id>/stop/", BrowserRunStopView.as_view(), name="engine-browser-run-stop"),
]
