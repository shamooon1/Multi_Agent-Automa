"""Authenticated internal API for sequential plan runs."""

from typing import Any

from django.urls import path
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from engine.api.runs import InternalEngineAuthentication
from engine.gateway.idempotency import DjangoIdempotencyStore
from engine.services.plan_runs import PlanRunService

plan_run_service = PlanRunService(idempotency_store=DjangoIdempotencyStore())


class PlanRunListCreateView(APIView):
    """POST /api/engine/plan-runs/ — enqueue one validated Plan."""

    authentication_classes = [InternalEngineAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request: Any) -> Response:
        data = request.data if isinstance(request.data, dict) else {}
        body_user_id = data.get("user_id")
        if not body_user_id or str(body_user_id) != request.user.user_id:
            return Response(
                {"detail": "user_id does not match the authenticated user"},
                status=403,
            )

        try:
            snapshot = plan_run_service.create_plan_run(
                session_id=data.get("session_id", ""),
                user_id=str(body_user_id),
                plan=data.get("plan"),
                budget=data.get("budget"),
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)

        return Response(snapshot, status=202)


class PlanRunDetailView(APIView):
    """GET /api/engine/plan-runs/{plan_run_id}/ — poll plan-run state."""

    authentication_classes = [InternalEngineAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request: Any, plan_run_id: str) -> Response:
        snapshot = plan_run_service.get_plan_run(plan_run_id)
        if snapshot is None:
            return Response({"detail": "plan run not found"}, status=404)
        return Response(snapshot, status=200)


urlpatterns = [
    path("", PlanRunListCreateView.as_view(), name="engine-plan-runs-list"),
    path("<str:plan_run_id>/", PlanRunDetailView.as_view(), name="engine-plan-runs-detail"),
]
