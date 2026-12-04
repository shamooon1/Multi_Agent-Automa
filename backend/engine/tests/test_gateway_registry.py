from django.test import SimpleTestCase

from engine.gateway.exceptions import (
    InvalidToolDefinitionError,
    ToolNotAllowedError,
    ToolSchemaStatusError,
)
from engine.gateway.registry import (
    DEPRECATED_SCHEMA_STATUS,
    ToolDefinition,
    ToolRegistry,
    normalize_tool_definition,
)

ALLOWED_ID = "GITHUB_CREATE_AN_ISSUE"


def active_tool(tool_id=ALLOWED_ID):
    return ToolDefinition(
        tool_id=tool_id,
        toolkit="github",
        name="Create issue",
        description="Create a GitHub issue",
        input_schema={
            "type": "object",
            "required": ["owner", "repo", "title"],
            "properties": {
                "owner": {"type": "string"},
                "repo": {"type": "string"},
                "title": {"type": "string"},
            },
        },
    )


class ToolDefinitionTests(SimpleTestCase):
    def test_composio_deprecation_is_normalized_to_schema_status(self):
        raw = {
            "slug": ALLOWED_ID,
            "name": "Create issue",
            "description": "Create an issue",
            "toolkit": {"slug": "github"},
            "input_parameters": {"type": "object", "required": ["title"]},
            "is_deprecated": True,
        }
        tool = normalize_tool_definition(raw)
        self.assertEqual(tool.schema_status, DEPRECATED_SCHEMA_STATUS)
        self.assertEqual(tool.toolkit, "github")

    def test_active_status_is_default(self):
        tool = normalize_tool_definition(
            {"slug": ALLOWED_ID, "toolkit": "github", "name": "Create issue"}
        )
        self.assertEqual(tool.schema_status, "active")
        self.assertEqual(tool.input_schema, {})

    def test_missing_slug_is_rejected(self):
        with self.assertRaises(InvalidToolDefinitionError):
            normalize_tool_definition({"name": "No slug"})


class ToolRegistryTests(SimpleTestCase):
    def test_allowed_tool_is_returned(self):
        registry = ToolRegistry([active_tool()])
        self.assertEqual(registry.get(ALLOWED_ID).tool_id, ALLOWED_ID)
        self.assertEqual(registry.allowed_ids(), frozenset({ALLOWED_ID}))

    def test_tool_outside_whitelist_is_rejected(self):
        registry = ToolRegistry([active_tool()])
        with self.assertRaises(ToolNotAllowedError):
            registry.get("GMAIL_SEND_EMAIL")

    def test_deprecated_schema_status_is_rejected(self):
        deprecated = active_tool().model_copy(
            update={"schema_status": DEPRECATED_SCHEMA_STATUS}
        )
        with self.assertRaises(ToolSchemaStatusError):
            ToolRegistry([deprecated])

    def test_invalid_schema_status_is_rejected(self):
        invalid = active_tool().model_copy(update={"schema_status": "bogus"})
        with self.assertRaises(ToolSchemaStatusError):
            ToolRegistry([invalid])

    def test_deprecated_tool_is_not_exposed_as_allowed(self):
        deprecated = active_tool().model_copy(
            update={"schema_status": DEPRECATED_SCHEMA_STATUS}
        )
        with self.assertRaises(ToolSchemaStatusError):
            deprecated_registry = ToolRegistry([])
            deprecated_registry._by_id[ALLOWED_ID] = deprecated
            deprecated_registry.get(ALLOWED_ID)

    def test_duplicate_definition_is_rejected(self):
        with self.assertRaises(InvalidToolDefinitionError):
            ToolRegistry([active_tool(), active_tool()])
