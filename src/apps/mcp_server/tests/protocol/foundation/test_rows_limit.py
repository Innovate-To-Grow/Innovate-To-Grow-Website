"""``view-mcp-rows``: a connection may read so many records an hour through MCP. Then a read that returns records is
refused (bulk exports belong in I2G Admin's own export), while reads of no records and writes still run."""

from types import SimpleNamespace
from unittest.mock import patch

from django.core.cache import caches
from django.test import SimpleTestCase, override_settings

from apps.core.services.request_limits.view_limits import ViewRate, view_rate
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.services.limits import count_read_rows, read_rows_retry_after, tool_calls
from apps.mcp_server.tests.protocol.runner.base import RunnerTestCase

CONNECTION = SimpleNamespace(pk="c1")


def rows_only(requests, period=3600):
    """Only the records budget is on (no call limits)."""

    def rate(scope):
        return ViewRate(requests, period) if scope == tool_calls.ROWS_SCOPE else None

    return patch.object(tool_calls, "view_rate", side_effect=rate)


def clear_caches():
    for cache in caches.all():
        cache.clear()


@override_settings(REQUEST_RATE_LIMITS_ENABLED=False)
class RowsBudgetTests(SimpleTestCase):
    def setUp(self):
        clear_caches()
        clock = patch.object(tool_calls.context, "clock", return_value=1_000.0)
        clock.start()
        self.addCleanup(clock.stop)

    def test_the_default_is_a_thousand_records_an_hour(self):
        self.assertEqual(view_rate(tool_calls.ROWS_SCOPE), ViewRate(1000, 3600))

    def test_nothing_is_counted_when_the_scope_is_off(self):
        with patch.object(tool_calls, "view_rate", return_value=None), patch.object(tool_calls.store, "hit") as hit:
            count_read_rows(CONNECTION, 10)
            self.assertIsNone(read_rows_retry_after(CONNECTION))
        hit.assert_not_called()

    def test_records_add_up_per_connection_until_the_budget_is_spent(self):
        with rows_only(5):
            count_read_rows(CONNECTION, 3)
            count_read_rows(CONNECTION, 0)
            self.assertIsNone(read_rows_retry_after(CONNECTION))
            count_read_rows(CONNECTION, 2)
            self.assertEqual(read_rows_retry_after(CONNECTION), 2600)  # the rest of the hour
            self.assertIsNone(read_rows_retry_after(SimpleNamespace(pk="c2")))


@override_settings(REQUEST_RATE_LIMITS_ENABLED=False)
class RowsBudgetCallTests(RunnerTestCase):
    def setUp(self):
        super().setUp()
        clear_caches()

    def test_a_spent_budget_refuses_only_reads_that_return_records(self):
        with rows_only(5):
            self.assertFalse(self.mcp.call("records", {"rows": 3})["isError"])
            crossing = self.mcp.call("records", {"rows": 3})
            refused = self.mcp.call("records", {"rows": 1})
            echo = self.mcp.call("echo", {"text": "hi"})
            write = self.mcp.call("rename_me", {"name": "Eve"})

        self.assertEqual(len(crossing["structuredContent"]["results"]), 3)  # the read that crosses it still returns
        self.assertTrue(refused["isError"])
        text = refused["content"][0]["text"]
        self.assertIn("This connection has read its hourly share of records.", text)
        self.assertIn("use the export in I2G Admin", text)
        self.assertNotIn("structuredContent", refused)
        refusal = McpCallLog.objects.get(status=McpCallLog.Status.RATE_LIMITED)
        self.assertEqual(refusal.tool, "records")
        self.assertFalse(echo["isError"])
        self.assertFalse(write["isError"])
