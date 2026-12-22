"""``tools/list`` shows only the tools the connection's access level covers, with their annotations and schema."""

from django.core.cache import cache
from django.test import TestCase

from apps.mcp_server.models import McpConnection
from apps.mcp_server.services.tools import all_tools
from apps.mcp_server.services.tools.core import APPROVAL_NOTE, FULL, WRITE, Tool
from apps.mcp_server.tests.helpers import McpTestClient, make_admin, make_connection, make_token
from apps.mcp_server.tests.protocol.runner.tools import registered

Level = McpConnection.AccessLevel


class ToolsListTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_admin()

    def tools(self, level):
        mcp = McpTestClient(make_token(make_connection(self.owner, access_level=level)))
        with registered():
            return {tool["name"]: tool for tool in mcp.post("tools/list").json()["result"]["tools"]}

    def test_each_level_sees_its_tools_in_name_order(self):
        self.assertEqual(list(self.tools(Level.READ)), ["big", "echo", "records"])
        after_echo = ["guarded_rename", "notify", "records", "rename_me"]
        self.assertEqual(list(self.tools(Level.WRITE)), ["big", "echo", *after_echo])
        self.assertEqual(list(self.tools(Level.FULL)), ["big", "destroy", "echo", *after_echo])

    def test_annotations_follow_access_preview_and_side_effects(self):
        tools = self.tools(Level.FULL)

        self.assertEqual(
            tools["echo"]["annotations"],
            {
                "title": "Echo",
                "readOnlyHint": True,
                "destructiveHint": False,
                "idempotentHint": True,
                "openWorldHint": False,
            },
        )
        self.assertFalse(tools["rename_me"]["annotations"]["readOnlyHint"])
        # A writing tool may overwrite or delete unless it declares itself additive (MCP: false = additive only).
        self.assertTrue(tools["rename_me"]["annotations"]["destructiveHint"])
        self.assertTrue(tools["notify"]["annotations"]["openWorldHint"])
        self.assertTrue(tools["destroy"]["annotations"]["destructiveHint"])

    def test_destructive_flag_marks_additive_writers(self):
        def hint(**kwargs):
            return Tool("t", "T", "d", lambda ctx, args: None, **kwargs).annotations()["destructiveHint"]

        self.assertFalse(hint(access=WRITE, destructive=False))
        self.assertTrue(hint(access=WRITE, destructive=True))
        self.assertTrue(hint(access=FULL))
        self.assertFalse(hint(destructive=True))  # a read-only tool never is

    def test_real_tools_advertise_destructive_unless_create_only(self):
        hints = {tool.name: tool.annotations()["destructiveHint"] for tool in all_tools()}
        for name in ("create_record", "cms_create_page", "cms_insert_block"):
            self.assertFalse(hints[name], name)
        for name in (
            "update_record",
            "delete_record",
            "cms_update_page",
            "cms_update_block",
            "cms_replace_blocks",
            "cms_move_blocks",
            "cms_delete_block",
        ):
            self.assertTrue(hints[name], name)
        self.assertFalse(hints["search_records"])

    def test_schemas_are_closed_objects_with_no_way_to_approve_a_call(self):
        tools = self.tools(Level.FULL)

        echo = tools["echo"]["inputSchema"]
        self.assertEqual(
            echo, {"type": "object", "properties": {"text": {"type": "string"}}, "additionalProperties": False}
        )
        # An approval happens in I2G Admin only: no tool takes a code or anything else that could stand for one.
        destroy = tools["destroy"]["inputSchema"]
        self.assertEqual(set(destroy["properties"]), {"name", "fail", "partial", "side_effect"})
        self.assertIs(destroy["additionalProperties"], False)
        self.assertEqual(set(tools["destroy"]), {"name", "title", "description", "inputSchema", "annotations"})

    def test_every_full_access_tool_explains_its_approval(self):
        full = [tool for tool in all_tools() if tool.access == FULL]

        self.assertTrue(full)
        for tool in full:
            self.assertTrue(tool.needs_approval, tool.name)
            self.assertTrue(tool.approval_reason, tool.name)
            self.assertIn(APPROVAL_NOTE, tool.description, tool.name)
            self.assertNotIn("confirmation_code", tool.schema()["properties"], tool.name)
