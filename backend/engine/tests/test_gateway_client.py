from django.test import SimpleTestCase

from engine.gateway.client import ComposioToolGateway
from engine.gateway.exceptions import ToolRateLimitError
from engine.gateway.resilience import CircuitBreaker, RetryPolicy

USER_A = "user-a"
USER_B = "user-b"
TOOL_ID = "GITHUB_CREATE_AN_ISSUE"


class FakeTools:
    def __init__(self, get_results=None, execute_results=None):
        self.get_results = list(get_results or [])
        self.execute_results = list(execute_results or [])
        self.get_calls = []
        self.execute_calls = []

    def get(self, *, user_id, tools=None):
        self.get_calls.append({"user_id": user_id, "tools": tools})
        item = self.get_results.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def execute(
        self,
        *,
        slug,
        arguments,
        user_id,
        connected_account_id=None,
        version=None,
        dangerously_skip_version_check=None,
    ):
        self.execute_calls.append(
            {
                "slug": slug,
                "arguments": arguments,
                "user_id": user_id,
                "connected_account_id": connected_account_id,
                "version": version,
                "dangerously_skip_version_check": dangerously_skip_version_check,
            }
        )
        item = self.execute_results.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FakeConnectedAccounts:
    def __init__(self, items=None):
        self.items = list(items or [])
        self.calls = []

    def list(self, **kwargs):
        self.calls.append(dict(kwargs))
        wanted_users = set(kwargs.get("user_ids") or [])
        wanted_toolkits = set(kwargs.get("toolkit_slugs") or [])
        items = self.items
        if wanted_users:
            items = [
                item
                for item in items
                if item.get("user_id") in wanted_users
            ]
        if wanted_toolkits:
            items = [
                item
                for item in items
                if (item.get("toolkit") or {}).get("slug") in wanted_toolkits
            ]
        return {"items": items, "total_items": len(items)}


class FakeLowLevelClient:
    def __init__(self, tools, connected_accounts=None):
        self.tools = tools
        self.connected_accounts = connected_accounts or FakeConnectedAccounts()


class HTTP429(Exception):
    status_code = 429


class GatewayClientTests(SimpleTestCase):
    def make_gateway(self, tools, max_attempts=1, connected_accounts=None):
        captured = {}

        def factory(**kwargs):
            captured.update(kwargs)
            return FakeLowLevelClient(tools, connected_accounts)

        policy = RetryPolicy(
            max_attempts=max_attempts,
            base_delay=0.0,
            sleep=lambda _: None,
            random_fn=lambda: 0.0,
        )
        gateway = ComposioToolGateway(
            api_key="test-key",
            client_factory=factory,
            policy=policy,
            breaker=CircuitBreaker(failure_threshold=100),
        )
        return gateway, captured

    def test_list_tools_uses_explicit_user_id(self):
        tools = FakeTools(
            get_results=[
                [
                    {
                        "slug": TOOL_ID,
                        "name": "Create issue",
                        "toolkit": {"slug": "github"},
                        "input_parameters": {"type": "object"},
                    }
                ]
            ]
        )
        gateway, captured = self.make_gateway(tools)

        definitions = gateway.list_tools(USER_A, [TOOL_ID])

        self.assertEqual(definitions[0].tool_id, TOOL_ID)
        self.assertEqual(tools.get_calls[0]["user_id"], USER_A)
        self.assertEqual(tools.get_calls[0]["tools"], [TOOL_ID])
        self.assertEqual(captured["api_key"], "test-key")
        self.assertGreaterEqual(captured["timeout"], 1)

    def test_execute_uses_explicit_user_id_and_maps_response(self):
        tools = FakeTools(
            execute_results=[
                {"successful": True, "data": {"ok": True}, "error": None}
            ]
        )
        gateway, _ = self.make_gateway(tools)

        result = gateway.execute(
            user_id=USER_B,
            tool_id=TOOL_ID,
            arguments={"title": "Hi"},
            toolkit="github",
        )

        self.assertTrue(result.success)
        self.assertEqual(result.data, {"ok": True})
        self.assertEqual(tools.execute_calls[0]["user_id"], USER_B)
        self.assertEqual(tools.execute_calls[0]["arguments"], {"title": "Hi"})
        # No version known: Composio requires an explicit opt-in to "latest".
        self.assertTrue(tools.execute_calls[0]["dangerously_skip_version_check"])

    def test_execute_pins_version_seen_when_tools_were_loaded(self):
        tools = FakeTools(
            execute_results=[{"successful": True, "data": {}, "error": None}]
        )
        gateway, _ = self.make_gateway(tools)
        gateway._tool_versions[TOOL_ID] = "20250905_00"

        gateway.execute(user_id=USER_B, tool_id=TOOL_ID, arguments={}, toolkit="github")

        self.assertEqual(tools.execute_calls[0]["version"], "20250905_00")
        self.assertIsNone(tools.execute_calls[0]["dangerously_skip_version_check"])

    def test_429_is_translated_and_retried_without_semantic_logic(self):
        tools = FakeTools(
            execute_results=[
                HTTP429("rate limited"),
                {"successful": True, "data": {"ok": True}, "error": None},
            ]
        )
        gateway, _ = self.make_gateway(tools, max_attempts=2)

        result = gateway.execute(
            user_id=USER_A, tool_id=TOOL_ID, arguments={}, toolkit="github"
        )

        self.assertTrue(result.success)
        self.assertEqual(len(tools.execute_calls), 2)

    def test_missing_user_id_is_rejected(self):
        tools = FakeTools()
        gateway, _ = self.make_gateway(tools)
        with self.assertRaises(ValueError):
            gateway.list_tools("")
        with self.assertRaises(ValueError):
            gateway.execute("", TOOL_ID, {})

    def test_connected_accounts_use_real_user_and_strip_credentials(self):
        accounts = FakeConnectedAccounts(
            [
                {
                    "id": "ca_user_a",
                    "user_id": USER_A,
                    "toolkit": {"slug": "github"},
                    "status": "ACTIVE",
                    "is_disabled": False,
                    "data": {"access_token": "super-secret"},
                },
                {
                    "id": "ca_user_b",
                    "user_id": USER_B,
                    "toolkit": {"slug": "github"},
                    "status": "ACTIVE",
                    "is_disabled": False,
                },
            ]
        )
        gateway, _ = self.make_gateway(FakeTools(), connected_accounts=accounts)

        result = gateway.list_connected_accounts(USER_A, ["github"])

        self.assertEqual(accounts.calls[0]["user_ids"], [USER_A])
        self.assertEqual(accounts.calls[0]["toolkit_slugs"], ["github"])
        self.assertEqual([account.id for account in result], ["ca_user_a"])
        self.assertEqual(result[0].status, "ACTIVE")
        self.assertNotIn("super-secret", str(result[0].model_dump()))

    def test_connected_accounts_reject_missing_user_id(self):
        gateway, _ = self.make_gateway(FakeTools())
        with self.assertRaises(ValueError):
            gateway.list_connected_accounts("")

    def test_translation_helper_maps_429(self):
        from engine.gateway.client import _translate_exception

        self.assertIsInstance(_translate_exception(HTTP429("x")), ToolRateLimitError)
