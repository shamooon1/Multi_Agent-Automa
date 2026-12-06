"""Connect picks the right Composio auth config for each kind of toolkit."""

from types import SimpleNamespace as N
from unittest.mock import MagicMock

from django.test import TestCase

from engine.gateway.client import ComposioToolGateway, ConnectionNotNeeded
from engine.gateway.exceptions import ToolPermanentError


def detail(mode, creation_required=()):
    return N(
        mode=mode,
        fields=N(auth_config_creation=N(required=list(creation_required), optional=[])),
    )


def gateway_for(meta, existing=()):
    fake = MagicMock()
    fake.client.auth_configs.list.return_value = N(items=list(existing))
    fake.client.toolkits.retrieve.return_value = meta
    fake.client.auth_configs.create.return_value = N(auth_config=N(id="ac_new"))
    fake.connected_accounts.link.return_value = N(id="cr", redirect_url="https://connect/x", status="INITIATED")
    return ComposioToolGateway(api_key="k", client_factory=lambda **_: fake), fake


class AuthPlanTests(TestCase):
    def test_existing_auth_config_is_reused(self):
        gateway, fake = gateway_for(None, existing=[N(id="ac_1", created_at="2026")])
        gateway.initiate_connection("u", "gmail", "cb")
        fake.client.auth_configs.create.assert_not_called()
        self.assertEqual(fake.connected_accounts.link.call_args.kwargs["auth_config_id"], "ac_1")

    def test_composio_managed_oauth(self):
        gateway, fake = gateway_for(N(composio_managed_auth_schemes=["OAUTH2"], auth_config_details=[detail("OAUTH2", ["client_id"])]))
        gateway.initiate_connection("u", "googledocs", "cb")
        self.assertEqual(
            fake.client.auth_configs.create.call_args.kwargs["auth_config"]["type"],
            "use_composio_managed_auth",
        )

    def test_api_key_toolkit_uses_custom_auth_and_hosted_key_page(self):
        gateway, fake = gateway_for(N(composio_managed_auth_schemes=[], auth_config_details=[detail("API_KEY")]))
        result = gateway.initiate_connection("u", "firecrawl", "cb")
        self.assertEqual(
            fake.client.auth_configs.create.call_args.kwargs["auth_config"],
            {"type": "use_custom_auth", "auth_scheme": "API_KEY"},
        )
        self.assertEqual(result["redirect_url"], "https://connect/x")

    def test_no_auth_toolkit_needs_no_connection(self):
        gateway, _ = gateway_for(N(composio_managed_auth_schemes=[], auth_config_details=[detail("NO_AUTH")]))
        with self.assertRaises(ConnectionNotNeeded):
            gateway.initiate_connection("u", "composio_search", "cb")

    def test_oauth_without_managed_app_explains_developer_setup(self):
        gateway, fake = gateway_for(N(composio_managed_auth_schemes=[], auth_config_details=[detail("OAUTH2", ["client_id", "client_secret"])]))
        with self.assertRaises(ToolPermanentError) as ctx:
            gateway.initiate_connection("u", "figma", "cb")
        self.assertIn("client ID and secret", str(ctx.exception))
        fake.client.auth_configs.create.assert_not_called()
