"""Provider-neutral toolkit synchronization tests."""

from django.test import TestCase

from engine.models import ManagedTool, Toolkit
from engine.services.toolkit_sync import ToolkitSyncService


class FakeProvider:
    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error
        self.calls = []

    def fetch_toolkit(self, slug):
        self.calls.append(slug)
        if self.error is not None:
            raise self.error
        return self.payload


def toolkit_payload():
    return {
        "slug": "github",
        "name": "GitHub",
        "description": "Source control",
        "domains": ["it"],
        "tools": [
            {
                "slug": "GITHUB_CREATE_AN_ISSUE",
                "name": "Create an issue",
                "description": "Create a GitHub issue",
                "input_schema": {"type": "object"},
                "output_schema": {"type": "object"},
                "risk_level": "high",
                "is_mutating": True,
            },
            {
                "slug": "GITHUB_GET_A_REPOSITORY",
                "name": "Get repository",
                "input_schema": {"type": "object"},
            },
        ],
    }


class ToolkitSyncTests(TestCase):
    def test_successful_sync_creates_records_without_enabling_tools(self):
        provider = FakeProvider(toolkit_payload())
        service = ToolkitSyncService(provider=provider)

        result = service.sync_toolkit("github")

        self.assertEqual(result["status"], "synced")
        self.assertEqual(result["tool_count"], 2)
        self.assertEqual(provider.calls, ["github"])

        toolkit = Toolkit.objects.get(slug="github")
        self.assertEqual(toolkit.sync_status, Toolkit.SYNC_SYNCED)
        self.assertIsNotNone(toolkit.last_synced_at)
        self.assertEqual(toolkit.tool_count, 2)
        self.assertEqual(toolkit.domains, ["it"])
        tools = ManagedTool.objects.filter(toolkit=toolkit)
        self.assertEqual(tools.count(), 2)
        self.assertFalse(tools.filter(is_enabled=True).exists())
        self.assertTrue(
            tools.get(slug="GITHUB_CREATE_AN_ISSUE").is_mutating
        )

    def test_sync_is_idempotent_and_preserves_manual_enablement(self):
        provider = FakeProvider(toolkit_payload())
        service = ToolkitSyncService(provider=provider)

        service.sync_toolkit("github")
        tool = ManagedTool.objects.get(slug="GITHUB_CREATE_AN_ISSUE")
        tool.is_enabled = True
        tool.save(update_fields=["is_enabled"])

        service.sync_toolkit("github")

        self.assertEqual(Toolkit.objects.filter(slug="github").count(), 1)
        self.assertEqual(
            ManagedTool.objects.filter(toolkit__slug="github").count(), 2
        )
        tool.refresh_from_db()
        self.assertTrue(tool.is_enabled)

    def test_sync_accepts_direct_metadata_without_a_provider_call(self):
        provider = FakeProvider(error=AssertionError("provider should not run"))
        service = ToolkitSyncService(provider=provider)

        result = service.sync_toolkit("github", metadata=toolkit_payload())

        self.assertEqual(result["status"], "synced")
        self.assertEqual(provider.calls, [])

    def test_sync_failure_is_recorded_on_the_toolkit(self):
        provider = FakeProvider(error=RuntimeError("live Composio unavailable"))
        service = ToolkitSyncService(provider=provider)

        result = service.sync_toolkit("github")

        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error"], "toolkit_sync_failed")
        self.assertNotIn("live Composio unavailable", result["error"])
        toolkit = Toolkit.objects.get(slug="github")
        self.assertEqual(toolkit.sync_status, Toolkit.SYNC_FAILED)
        self.assertIsNone(toolkit.last_synced_at)
        self.assertEqual(toolkit.tool_count, 0)

    def test_sync_failure_never_returns_provider_details_or_secrets(self):
        secret = "api_key=super-secret Bearer ca_live_123"
        service = ToolkitSyncService(
            provider=FakeProvider(error=RuntimeError(secret))
        )

        result = service.sync_toolkit("github")

        self.assertEqual(result["error"], "toolkit_sync_failed")
        self.assertNotIn("super-secret", str(result))
        self.assertNotIn("ca_live_123", str(result))
        self.assertNotIn("RuntimeError", str(result))

    def test_sync_failure_preserves_existing_tools(self):
        service = ToolkitSyncService(provider=FakeProvider(toolkit_payload()))
        service.sync_toolkit("github")
        failing = ToolkitSyncService(
            provider=FakeProvider(error=RuntimeError("provider down"))
        )

        failing.sync_toolkit("github")

        self.assertEqual(
            ManagedTool.objects.filter(toolkit__slug="github").count(), 2
        )
        self.assertEqual(
            Toolkit.objects.get(slug="github").sync_status,
            Toolkit.SYNC_FAILED,
        )

    def test_sync_toolkits_validates_and_deduplicates_slugs(self):
        provider = FakeProvider(toolkit_payload())
        service = ToolkitSyncService(provider=provider)

        results = service.sync_toolkits(["github", "github"])

        self.assertEqual(len(results), 1)
        self.assertEqual(provider.calls, ["github"])

    def test_sync_toolkits_rejects_empty_or_non_array_input(self):
        service = ToolkitSyncService(provider=FakeProvider(toolkit_payload()))

        with self.assertRaises(ValueError):
            service.sync_toolkits([])
        with self.assertRaises(ValueError):
            service.sync_toolkits("github")
