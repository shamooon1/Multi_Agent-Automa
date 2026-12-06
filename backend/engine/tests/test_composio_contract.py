"""Regression tests for the pinned Composio SDK contract.

These tests do not make network calls. They fail if the installed SDK stops
providing the methods the toolkit sync and connection code rely on.
"""

import inspect
import os
from unittest.mock import patch

from composio import Composio
from django.test import TestCase

from engine.gateway.client import ComposioToolGateway
from engine.services.toolkit_sync import (
    ComposioToolkitProvider,
    ToolkitSyncError,
    ToolkitSyncService,
)


class FakeToolkits:
    def __init__(self):
        self.calls = []

    def get(self, slug=None):
        self.calls.append(slug)
        return {
            "slug": slug,
            "name": "GitHub",
            "meta": {"description": "Source control"},
        }


class FakeRawTools:
    def __init__(self):
        self.calls = []

    def get_raw_composio_tools(self, **kwargs):
        self.calls.append(kwargs)
        return [
            {
                "slug": "GITHUB_GET_A_REPOSITORY",
                "name": "Get repository",
                "human_description": "Read a repository",
                "input_parameters": {"type": "object"},
                "output_parameters": {"type": "object"},
            }
        ]


class FakeComposio:
    last = None

    def __init__(self, **kwargs):
        type(self).last = self
        self.kwargs = kwargs
        self.toolkits = FakeToolkits()
        self.tools = FakeRawTools()


class FakeConnectedAccounts:
    def __init__(self):
        self.calls = []

    def list(self, **kwargs):
        self.calls.append(kwargs)
        return {
            "items": [
                {
                    "id": "ca_test",
                    "user_id": kwargs["user_ids"][0],
                    "toolkit": {"slug": "github"},
                    "status": "ACTIVE",
                }
            ]
        }


class FakeGatewayClient:
    def __init__(self):
        self.connected_accounts = FakeConnectedAccounts()
        self.tools = object()


class FakeSyncProvider:
    def fetch_toolkit(self, slug):
        return {
            "slug": slug,
            "name": "GitHub",
            "tools": [{"slug": "GITHUB_GET_A_REPOSITORY"}],
        }


class ComposioSdkContractTests(TestCase):
    def test_toolkit_provider_uses_expected_sdk_methods(self):
        with patch("composio.Composio", FakeComposio):
            provider = ComposioToolkitProvider(api_key="contract-test-key")
            payload = provider.fetch_toolkit("github")

        client = FakeComposio.last
        self.assertEqual(client.kwargs["api_key"], "contract-test-key")
        self.assertEqual(client.toolkits.calls, ["github"])
        self.assertEqual(
            client.tools.calls,
            [{"toolkits": ["github"], "limit": 1000}],
        )
        self.assertEqual(payload["slug"], "github")
        self.assertEqual(
            payload["tools"][0]["slug"], "GITHUB_GET_A_REPOSITORY"
        )

    def test_installed_sdk_exposes_required_methods_and_arguments(self):
        client = Composio(api_key="contract-test-key")

        toolkit_get = inspect.signature(client.toolkits.get)
        raw_tools = inspect.signature(client.tools.get_raw_composio_tools)
        connected_list = inspect.signature(client.connected_accounts.list)
        tools_get = inspect.signature(client.tools.get)
        tools_execute = inspect.signature(client.tools.execute)

        self.assertIn("slug", toolkit_get.parameters)
        self.assertIn("toolkits", raw_tools.parameters)
        self.assertIn("limit", raw_tools.parameters)
        self.assertIn("user_ids", connected_list.parameters)
        self.assertIn("toolkit_slugs", connected_list.parameters)
        self.assertIn("user_id", tools_get.parameters)
        self.assertIn("tools", tools_get.parameters)
        self.assertIn("user_id", tools_execute.parameters)
        self.assertIn("slug", tools_execute.parameters)
        self.assertIn("arguments", tools_execute.parameters)

    def test_default_connection_gateway_uses_expected_sdk_surface(self):
        gateway = ComposioToolGateway(
            client_factory=lambda **kwargs: FakeGatewayClient()
        )

        accounts = gateway.list_connected_accounts(
            "user-1", toolkit_slugs=["github"]
        )

        self.assertEqual(len(accounts), 1)
        self.assertEqual(accounts[0].id, "ca_test")
        self.assertEqual(accounts[0].toolkit_slug, "github")
        self.assertTrue(accounts[0].is_disabled is False)

    def test_fake_sync_path_needs_no_live_composio_api_key(self):
        with patch.dict(os.environ, {"COMPOSIO_API_KEY": ""}, clear=False):
            provider = ComposioToolkitProvider()
            self.assertEqual(provider.api_key, "")
            with self.assertRaises(ToolkitSyncError):
                provider.fetch_toolkit("github")

            result = ToolkitSyncService(
                provider=FakeSyncProvider()
            ).sync_toolkit("github")

        self.assertEqual(result["status"], "synced")
        self.assertEqual(result["tool_count"], 1)
