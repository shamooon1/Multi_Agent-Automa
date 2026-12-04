"""Authenticated per-user Composio connection status API."""

from dataclasses import asdict
from typing import Any

from django.urls import path
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from engine.api.runs import InternalEngineAuthentication
from engine.services.connections import get_connection_status


class ConnectionsView(APIView):
    """GET /api/engine/connections/ — status for enabled toolkits."""

    authentication_classes = [InternalEngineAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request: Any) -> Response:
        try:
            statuses = get_connection_status(request.user.user_id)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)

        return Response(
            {
                "connections": [asdict(status) for status in statuses],
                "count": len(statuses),
            }
        )


urlpatterns = [
    path("connections/", ConnectionsView.as_view(), name="engine-connections"),
]
