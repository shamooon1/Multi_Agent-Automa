"""Authenticated, non-streaming engine run API.

Authentication is an explicit internal Django-to-engine contract:
``X-Engine-Token`` plus ``X-Engine-User-Id``. No ``AllowAny`` is used. The
worker is dispatched through :class:`engine.services.runs.RunService`, so
LangGraph never executes in the Django request thread.
"""

import os
import secrets
from typing import Any

from django.conf import settings
from django.urls import path
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from engine.gateway.idempotency import DjangoIdempotencyStore
from engine.services.runs import RunService

INTERNAL_TOKEN_HEADER = "X-Engine-Token"
INTERNAL_USER_HEADER = "X-Engine-User-Id"


class EnginePrincipal:
    """Minimal authenticated principal for the internal contract."""

    def __init__(self, user_id: str) -> None:
        self.user_id = user_id
        self.id = user_id
        self.is_authenticated = True
        self.is_anonymous = False

    def __str__(self) -> str:
        return f"engine-user:{self.user_id}"


class InternalEngineAuthentication(BaseAuthentication):
    """Require a shared internal token and an explicit authenticated user id."""

    def authenticate(self, request: Any):
        configured = (
            getattr(settings, "ENGINE_INTERNAL_TOKEN", "")
            or os.getenv("ENGINE_INTERNAL_TOKEN", "")
        )
        if not configured:
            raise AuthenticationFailed(
                "internal engine authentication is not configured"
            )

        supplied = request.headers.get(INTERNAL_TOKEN_HEADER, "")
        if not supplied or not secrets.compare_digest(str(supplied), str(configured)):
            raise AuthenticationFailed("invalid internal authentication token")

        user_id = request.headers.get(INTERNAL_USER_HEADER, "")
        if not user_id:
            raise AuthenticationFailed("missing authenticated user id")
        return EnginePrincipal(str(user_id)), supplied

    def authenticate_header(self, request: Any) -> str:
        return "EngineToken"


run_service = RunService(idempotency_store=DjangoIdempotencyStore())


class RunListCreateView(APIView):
    """POST /api/engine/runs/ — enqueue one validated PlanStep."""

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
            snapshot = run_service.create_run(
                session_id=data.get("session_id", ""),
                user_id=str(body_user_id),
                step=data.get("step"),
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)

        return Response(snapshot, status=202)


class RunDetailView(APIView):
    """GET /api/engine/runs/{run_id}/ — poll run state and redacted result."""

    authentication_classes = [InternalEngineAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request: Any, run_id: str) -> Response:
        snapshot = run_service.get_run(run_id)
        if snapshot is None:
            return Response({"detail": "run not found"}, status=404)
        return Response(snapshot, status=200)


urlpatterns = [
    path("", RunListCreateView.as_view(), name="engine-runs-list"),
    path("<str:run_id>/", RunDetailView.as_view(), name="engine-runs-detail"),
]
