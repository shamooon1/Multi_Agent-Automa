"""Tests for per-user Composio connection status."""

import json
from dataclasses import asdict

from django.test import TestCase

from engine.gateway.client import ConnectedAccountInfo
from engine.models import ManagedTool, Toolkit
from engine.services.connections import (
    ConnectionStatus,
    get_connection_status,
)


class FakeConnectionGateway:
    def __init__(self, accounts=None, error=None, filter_user=True):
        self.accounts = list(accounts or [])
        self.error = error
        self.filter_user = filter_user
        self.calls = []

    def list_connected_accounts(self, user_id, toolkit_slugs=None):
        self.calls.append(
            {"user_id": user_id, "toolkit_slugs": list(toolkit_slugs or [])}
        )
        if self.error is not None:
            raise self.error
        if not self.filter_user:
            return self.accounts
        return [
            account
            for account in self.accounts
            if not account.user_id or account.user_id == user_id
        ]


class ConnectionServiceTests(TestCase):
    def setUp(self):
        self.github = Toolkit.objects.create(slug="github", name="GitHub")
        self.jira = Toolkit.objects.create(
            slug="jira", name="Jira", is_enabled=False
        )
        ManagedTool.objects.create(
            slug="GITHUB_CREATE_AN_ISSUE",
            name="Create issue",
            toolkit=self.github,
            is_enabled=True,
        )
        ManagedTool.objects.create(
            slug="GITHUB_GET_A_REPOSITORY",
            name="Get repository",
            toolkit=self.github,
            is_enabled=False,
        )
        ManagedTool.objects.create(
            slug="JIRA_CREATE_ISSUE",
            name="Create Jira issue",
            toolkit=self.jira,
            is_enabled=True,
        )

    def test_active_connection_returns_scoped_account_and_tool_count(self):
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

        statuses = get_connection_status(
            "user-a", ["github", "jira"], gateway=gateway
        )

        self.assertEqual(gateway.calls[0]["user_id"], "user-a")
        self.assertEqual(gateway.calls[0]["toolkit_slugs"], ["github"])
        github, jira = statuses
        self.assertTrue(github.connected)
        self.assertTrue(github.available)
        self.assertEqual(github.connected_account_ids, ["ca_user_a"])
        self.assertEqual(github.enabled_tool_count, 1)
        self.assertIsNone(github.error)
        self.assertEqual(github.message, "Connected.")

        self.assertFalse(jira.connected)
        self.assertFalse(jira.available)
        self.assertEqual(jira.error, "toolkit_disabled")
        self.assertEqual(jira.enabled_tool_count, 1)

    def test_absent_connection_is_clear_and_not_connected(self):
        gateway = FakeConnectionGateway([])

        statuses = get_connection_status("user-a", ["github"], gateway=gateway)

        status = statuses[0]
        self.assertFalse(status.connected)
        self.assertTrue(status.available)
        self.assertEqual(status.connected_account_ids, [])
        self.assertIn("No Composio connection", status.message)
        self.assertIsNone(status.error)

    def test_expired_connection_is_not_connected(self):
        gateway = FakeConnectionGateway(
            [
                ConnectedAccountInfo(
                    id="ca_expired",
                    user_id="user-a",
                    toolkit_slug="github",
                    status="EXPIRED",
                )
            ]
        )

        status = get_connection_status("user-a", ["github"], gateway=gateway)[0]

        self.assertFalse(status.connected)
        self.assertTrue(status.available)
        self.assertIn("EXPIRED", status.message)

    def test_one_user_cannot_receive_another_users_connection(self):
        gateway = FakeConnectionGateway(
            [
                ConnectedAccountInfo(
                    id="ca_user_a",
                    user_id="user-a",
                    toolkit_slug="github",
                    status="ACTIVE",
                ),
                ConnectedAccountInfo(
                    id="ca_user_b",
                    user_id="user-b",
                    toolkit_slug="github",
                    status="ACTIVE",
                ),
            ],
            filter_user=False,
        )

        status = get_connection_status("user-a", ["github"], gateway=gateway)[0]

        self.assertTrue(status.connected)
        self.assertEqual(status.connected_account_ids, ["ca_user_a"])
        self.assertNotIn("ca_user_b", status.connected_account_ids)

    def test_unknown_and_disabled_toolkits_are_unavailable(self):
        gateway = FakeConnectionGateway([])

        statuses = get_connection_status(
            "user-a", ["missing", "jira"], gateway=gateway
        )

        self.assertEqual(gateway.calls, [])
        missing, jira = statuses
        self.assertFalse(missing.available)
        self.assertEqual(missing.error, "toolkit_not_found")
        self.assertFalse(jira.available)
        self.assertEqual(jira.error, "toolkit_disabled")

    def test_default_covers_only_enabled_toolkits(self):
        gateway = FakeConnectionGateway([])

        statuses = get_connection_status("user-a", gateway=gateway)

        self.assertEqual([status.toolkit_slug for status in statuses], ["github"])
        self.assertEqual(gateway.calls[0]["toolkit_slugs"], ["github"])

    def test_provider_failure_does_not_leak_exception_text(self):
        gateway = FakeConnectionGateway(
            error=RuntimeError("api_key=super-secret-token")
        )

        statuses = get_connection_status("user-a", ["github"], gateway=gateway)

        payload = json.dumps([asdict(status) for status in statuses])
        self.assertNotIn("super-secret-token", payload)
        self.assertNotIn("api_key", payload)
        self.assertEqual(statuses[0].error, "connection_lookup_failed")

    def test_user_id_is_required(self):
        with self.assertRaises(ValueError):
            get_connection_status("", gateway=FakeConnectionGateway([]))
        with self.assertRaises(ValueError):
            get_connection_status("   ", gateway=FakeConnectionGateway([]))

    def test_empty_requested_list_returns_empty(self):
        self.assertEqual(get_connection_status("user-a", []), [])

    def test_connected_account_ids_only_include_active_enabled_accounts(self):
        gateway = FakeConnectionGateway(
            [
                ConnectedAccountInfo(
                    id="ca_active",
                    user_id="user-a",
                    toolkit_slug="github",
                    status="ACTIVE",
                ),
                ConnectedAccountInfo(
                    id="ca_disabled",
                    user_id="user-a",
                    toolkit_slug="github",
                    status="ACTIVE",
                    is_disabled=True,
                ),
                ConnectedAccountInfo(
                    id="ca_expired",
                    user_id="user-a",
                    toolkit_slug="github",
                    status="EXPIRED",
                ),
            ]
        )

        status = get_connection_status("user-a", ["github"], gateway=gateway)[0]

        self.assertTrue(status.connected)
        self.assertEqual(status.connected_account_ids, ["ca_active"])


class ConnectionStatusContractTests(TestCase):
    def test_status_has_required_fields(self):
        status = ConnectionStatus(
            toolkit_slug="github",
            connected=False,
            available=True,
        )
        self.assertEqual(
            set(asdict(status)),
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
