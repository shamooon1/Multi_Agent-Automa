"""In-app connect/disconnect flow (Composio-hosted OAuth)."""

from unittest.mock import patch

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from engine.gateway.client import ConnectedAccountInfo
from engine.gateway.exceptions import ToolPermanentError
from engine.models import Toolkit

TOKEN = "test-token"
AUTHORIZE_URL = "/api/engine/connections/authorize/"
DISCONNECT_URL = "/api/engine/connections/disconnect/"
HEADERS = {"HTTP_X_ENGINE_TOKEN": TOKEN, "HTTP_X_ENGINE_USER_ID": "user-a"}


class FakeGateway:
    def __init__(self, redirect_url="https://connect.composio.dev/link/abc", accounts=()):
        self.redirect_url = redirect_url
        self.accounts = list(accounts)
        self.initiated = []
        self.deleted = []

    def initiate_connection(self, user_id, toolkit_slug, callback_url):
        self.initiated.append((user_id, toolkit_slug, callback_url))
        if self.redirect_url == "error":
            raise ToolPermanentError("auth config missing")
        return {
            "connection_request_id": "cr_1",
            "redirect_url": self.redirect_url,
            "status": "INITIATED",
        }

    def list_connected_accounts(self, user_id, toolkit_slugs=None):
        return self.accounts

    def delete_connected_account(self, user_id, account_id):
        self.deleted.append((user_id, account_id))


@override_settings(ENGINE_INTERNAL_TOKEN=TOKEN, DEBUG=False)
class ConnectFlowApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        Toolkit.objects.create(slug="gmail", name="Gmail", is_enabled=True)

    def _patch(self, gateway):
        return patch("engine.services.connections.ComposioToolGateway", return_value=gateway)

    def test_requires_authentication(self):
        response = self.client.post(AUTHORIZE_URL, {"toolkit_slug": "gmail"}, format="json")
        self.assertIn(response.status_code, (401, 403))

    @patch.dict("os.environ", {"APP_BASE_URL": "http://localhost:3000"})
    def test_authorize_returns_redirect_and_callback_to_dashboard(self):
        gateway = FakeGateway()
        with self._patch(gateway):
            response = self.client.post(
                AUTHORIZE_URL, {"toolkit_slug": "Gmail"}, format="json", **HEADERS
            )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["redirect_url"], "https://connect.composio.dev/link/abc")
        self.assertEqual(response.data["toolkit_slug"], "gmail")
        user, slug, callback = gateway.initiated[0]
        self.assertEqual((user, slug), ("user-a", "gmail"))
        self.assertEqual(callback, "http://localhost:3000/dashboard/toolkits?connected=gmail")

    def test_unknown_toolkit_is_rejected(self):
        with self._patch(FakeGateway()):
            response = self.client.post(
                AUTHORIZE_URL, {"toolkit_slug": "nope"}, format="json", **HEADERS
            )
        self.assertEqual(response.status_code, 400)

    def test_gateway_error_is_a_readable_400(self):
        with self._patch(FakeGateway(redirect_url="error")):
            response = self.client.post(
                AUTHORIZE_URL, {"toolkit_slug": "gmail"}, format="json", **HEADERS
            )
        self.assertEqual(response.status_code, 400)
        self.assertIn("gmail", response.data["detail"])

    def test_disconnect_removes_only_that_toolkit(self):
        gateway = FakeGateway(
            accounts=[
                ConnectedAccountInfo(id="ca_1", user_id="user-a", toolkit_slug="gmail", status="ACTIVE"),
                ConnectedAccountInfo(id="ca_2", user_id="user-a", toolkit_slug="github", status="ACTIVE"),
            ]
        )
        with self._patch(gateway):
            response = self.client.post(
                DISCONNECT_URL, {"toolkit_slug": "gmail"}, format="json", **HEADERS
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(gateway.deleted, [("user-a", "ca_1")])


class NoAuthGateway(FakeGateway):
    def initiate_connection(self, user_id, toolkit_slug, callback_url):
        from engine.gateway.client import ConnectionNotNeeded

        raise ConnectionNotNeeded("no connection needed")


@override_settings(ENGINE_INTERNAL_TOKEN=TOKEN, DEBUG=False)
class NoAuthConnectApiTests(TestCase):
    def test_no_auth_toolkit_returns_status_not_error(self):
        Toolkit.objects.create(slug="composio_search", name="Search", is_enabled=True)
        with patch("engine.services.connections.ComposioToolGateway", return_value=NoAuthGateway()):
            response = APIClient().post(
                AUTHORIZE_URL, {"toolkit_slug": "composio_search"}, format="json", **HEADERS
            )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["status"], "no_auth")
