"""Authenticated planning endpoint for the engine orchestration path."""

from typing import Any

from django.urls import path
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from engine.api.runs import InternalEngineAuthentication
from engine.services.planning import PlanningService
from engine.services.tool_selection import DEFAULT_MAX_TOOLS, ToolSelectionError

planning_service = PlanningService()


class PlanCreateView(APIView):
    """POST /api/engine/plans/ — plan and select tools without executing."""

    authentication_classes = [InternalEngineAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request: Any) -> Response:
        data = request.data if isinstance(request.data, dict) else {}
        prompt = data.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            return Response({"detail": "prompt is required"}, status=400)

        body_user_id = data.get("user_id")
        if body_user_id and str(body_user_id) != request.user.user_id:
            return Response(
                {"detail": "user_id does not match the authenticated user"},
                status=403,
            )

        max_tools = data.get("max_tools", DEFAULT_MAX_TOOLS)
        if (
            not isinstance(max_tools, int)
            or isinstance(max_tools, bool)
            or max_tools <= 0
        ):
            return Response(
                {"detail": "max_tools must be a positive integer"}, status=400
            )

        try:
            payload = planning_service.create_plan(
                prompt,
                requested_tool_ids=data.get("requested_tool_ids"),
                max_tools=max_tools,
            )
        except ToolSelectionError as exc:
            return Response({"detail": str(exc)}, status=400)
        except Exception as exc:
            return Response(
                {"detail": f"planning failed: {type(exc).__name__}"},
                status=422,
            )

        payload["user_id"] = request.user.user_id
        status = 422 if payload.get("status") == "failed" else 200
        return Response(payload, status=status)


urlpatterns = [
    path("plans/", PlanCreateView.as_view(), name="engine-plans-create"),
]
