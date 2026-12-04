"""Authenticated API tests for per-user Composio connection status."""

from unittest.mock import patch

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from engine.gateway.client import ConnectedAccountInfo
from engine.models import Toolkit


TOKEN = "test-token"
CONNECTIONS_URL = "/api/engine/connections/"


def auth_headers(user_id="user-a", token=TOKEN):
    return {
        "HTTP_X_ENGINE_TOKEN": token,
        "HTTP_X_ENGINE_USER_ID": user_id,
    }


class FakeConnectionGateway:
    def __init__(self, accounts=None):
        self.accounts = list(accounts or [])
        self.calls = []

    def list_connected_accounts(self, user_id, toolkit_slugs=None):
        self.calls.append(
            {"user_id": user_id, "toolkit_slugs": list(toolkit_slugs or [])}
        )
        return self.accounts


@override_settings(ENGINE_INTERNAL_TOKEN=TOKEN, DEBUG=False)
class ConnectionsApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        Toolkit.objects.create(slug="github", name="GitHub", is_enabled=True)

    def test_unauthenticated_requests_fail(self):
        response = self.client.get(CONNECTIONS_URL)
        self.assertIn(response.status_code, (401, 403))

    def test_returns_status_for_authenticated_user(self):
        gateway = FakeConnectionGateway(
            [
                ConnectedAccountInfo(
                    id="ca_user_a",
                    user_id="user-a",
                    toolkit_slug="github",
                    status="ACTIVE",
                )
            ]
        )
        with patch(
            "engine.services.connections.ComposioToolGateway",
            return_value=gateway,
        ):
            response = self.client.get(
                CONNECTIONS_URL + "?user_id=user-b",
                **auth_headers("user-a"),
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(gateway.calls[0]["user_id"], "user-a")
        self.assertEqual(response.data["count"], 1)
        connection = response.data["connections"][0]
        self.assertEqual(
            set(connection),
            {
                "toolkit_slug",
                "connected",
                "available",
                "connected_account_ids",
                "enabled_tool_count",
                "error",
                "message",
            },
        )
        self.assertEqual(connection["toolkit_slug"], "github")
        self.assertTrue(connection["connected"])
        self.assertEqual(connection["connected_account_ids"], ["ca_user_a"])

    def test_missing_connection_is_reported_without_failure(self):
        gateway = FakeConnectionGateway([])
        with patch(
            "engine.services.connections.ComposioToolGateway",
            return_value=gateway,
        ):
            response = self.client.get(CONNECTIONS_URL, **auth_headers("user-a"))

        self.assertEqual(response.status_code, 200)
        connection = response.data["connections"][0]
        self.assertFalse(connection["connected"])
        self.assertTrue(connection["available"])
        self.assertIn("No Composio connection", connection["message"])

    def test_auth_requires_internal_token(self):
        response = self.client.get(
            CONNECTIONS_URL,
            HTTP_X_ENGINE_TOKEN="wrong-token",
            HTTP_X_ENGINE_USER_ID="user-a",
        )
        self.assertIn(response.status_code, (401, 403))
