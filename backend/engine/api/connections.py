"""Authenticated per-user Composio connection status API."""

from dataclasses import asdict
from typing import Any

from django.urls import path
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from engine.api.runs import InternalEngineAuthentication
from engine.services.connections import (
    ConnectionFlowError,
    disconnect,
    get_connection_status,
    start_connection,
)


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


class ConnectionAuthorizeView(APIView):
    """POST /api/engine/connections/authorize/ {toolkit_slug} -> redirect_url."""

    authentication_classes = [InternalEngineAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request: Any) -> Response:
        try:
            result = start_connection(
                request.user.user_id, request.data.get("toolkit_slug")
            )
        except ConnectionFlowError as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response(result, status=201)


class ConnectionDisconnectView(APIView):
    """POST /api/engine/connections/disconnect/ {toolkit_slug}."""

    authentication_classes = [InternalEngineAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request: Any) -> Response:
        try:
            result = disconnect(request.user.user_id, request.data.get("toolkit_slug"))
        except ConnectionFlowError as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response(result)


urlpatterns = [
    path(
        "connections/authorize/",
        ConnectionAuthorizeView.as_view(),
        name="engine-connections-authorize",
    ),
    path(
        "connections/disconnect/",
        ConnectionDisconnectView.as_view(),
        name="engine-connections-disconnect",
    ),
    path("connections/", ConnectionsView.as_view(), name="engine-connections"),
]
