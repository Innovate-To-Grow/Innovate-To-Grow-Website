"""The runner holds a call to its tool's published input schema (R2-F-01): an argument the tool does not declare is
refused before anything runs, never ignored (the refused call still counts toward the call rate, as every call does:
D-13). A write whose arguments hold text an MCP answer cut is refused too (R2-F-05 c): storing it would replace the
whole value with the cut copy."""

from unittest.mock import patch

from django.test import SimpleTestCase

from apps.mcp_server.models import McpApproval, McpCallLog, McpChange
from apps.mcp_server.services.tools.core import Tool, registry
from apps.mcp_server.services.tools.core.arguments import cut_value_path
from apps.mcp_server.services.tools.core.results import CUT_MARK

from ..runner.base import RunnerTestCase

CUT = f"The first part …{CUT_MARK}: 900 more characters]"
BUDGET = "apps.mcp_server.services.tools.core.runner.tool_call_retry_after"


def _echo(ctx, arguments):
    return {"echo": arguments}


OPEN = Tool("open_echo", "Open echo", "Takes any argument.", _echo, {"additionalProperties": True})


class UnknownArgumentTests(RunnerTestCase):
    def error(self, tool, arguments) -> str:
        result = self.mcp.call(tool, arguments)
        self.assertTrue(result["isError"], result)
        self.assertEqual(self.last_call().status, McpCallLog.Status.ERROR)
        return result["content"][0]["text"]

    def test_a_misspelled_argument_is_refused_and_nothing_runs(self):
        message = self.error("rename_me", {"nmae": "Eve"})

        self.assertEqual(
            message,
            "Unknown argument 'nmae' for rename_me, so nothing was done. Its arguments are: name, fail, partial, "
            "side_effect. Check the spelling and call it again with only those.",
        )
        self.assertEqual(self.first_name(), "Ada")
        self.assertFalse(McpChange.objects.exists())

    def test_several_unknown_arguments_and_a_tool_that_takes_none(self):
        message = self.error("notify", {"to": "555-0100", "text": "Hi"})

        self.assertEqual(
            message,
            "Unknown arguments 'to', 'text' for notify, so nothing was done. notify takes no arguments: call it again "
            "without any.",
        )
        self.assertEqual(self.last_call().side_effects, "")

    def test_a_destructive_call_with_an_unknown_argument_asks_no_one(self):
        self.error("destroy", {"name": "Eve", "dry_run": True})

        self.assertFalse(McpApproval.objects.exists())
        self.assertEqual(self.first_name(), "Ada")

    def test_arguments_are_checked_before_the_call_rate(self):
        """A misspelling is named even once the rate is spent: the rate is not even asked."""
        with patch(BUDGET, return_value=None) as budget:
            self.error("echo", {"txt": "hi"})
            budget.assert_not_called()
            self.assertFalse(self.mcp.call("echo", {"text": "hi"})["isError"])
            budget.assert_called_once()

    def test_a_schema_that_is_published_open_takes_any_argument(self):
        with patch.dict(registry._TOOLS, {OPEN.name: OPEN}):
            result = self.mcp.call("open_echo", {"anything": 1})

        self.assertFalse(result["isError"], result)
        self.assertEqual(result["structuredContent"], {"echo": {"anything": 1}})


class CutValueTests(RunnerTestCase):
    def test_a_write_that_would_store_a_cut_value_is_refused(self):
        result = self.mcp.call("rename_me", {"name": CUT})

        self.assertTrue(result["isError"])
        self.assertEqual(
            result["content"][0]["text"],
            f"Nothing was changed: name holds text an MCP answer cut (it contains '{CUT_MARK}'), so the write would "
            "store the cut copy instead of the whole value. Send the whole value, or leave that field out to keep "
            "what is stored.",
        )
        self.assertEqual(self.first_name(), "Ada")

    def test_a_read_may_quote_a_cut_value(self):
        result = self.mcp.call("echo", {"text": CUT})

        self.assertFalse(result["isError"], result)


class CutValuePathTests(SimpleTestCase):
    def test_the_path_names_where_the_cut_text_is(self):
        blocks = [{"data": {"body_html": "<p>Whole</p>"}}, {"data": {"body_html": CUT, "items": ["a", CUT]}}]

        self.assertEqual(cut_value_path({"blocks": blocks}), "blocks[1].data.body_html")
        self.assertEqual(cut_value_path({"fields": {"tags": ["a", CUT]}}), "fields.tags[1]")
        self.assertEqual(cut_value_path([CUT]), "[0]")
        self.assertEqual(cut_value_path(CUT), "the value")

    def test_whole_values_have_no_path(self):
        self.assertIsNone(cut_value_path({"text": "Read more …", "count": 3, "flag": None, "items": [1, 2.5]}))
