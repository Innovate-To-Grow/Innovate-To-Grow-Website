"""``view-mcp-rows`` (D-14): the records one Admin's MCP connections together read in an hour, summed from the call log
(D-13). Once the budget is spent, a read that returns records is refused (bulk exports belong in I2G Admin's own
export), while a read of one record, reads of no records and writes still run."""

import importlib
from datetime import timedelta
from unittest.mock import patch

from django.apps import apps as django_apps
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.core.models import RequestRateLimitPolicy
from apps.core.services.request_limits.view_limits import ViewRate, view_rate
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.services.limits import read_rows_retry_after, tool_calls
from apps.mcp_server.services.tools.admin.records.search import MAX_LIMIT, MAX_OFFSET
from apps.mcp_server.services.tools.core import Tool, ToolError, registry
from apps.mcp_server.tests.helpers import McpTestClient, make_admin, make_connection, make_token
from apps.mcp_server.tests.protocol.runner.base import RunnerTestCase

NOW = timezone.now()
MIGRATION = importlib.import_module("apps.mcp_server.migrations.0005_count_limits_from_call_log")


def rows_only(requests, period=3600):
    """Only the records budget is on (no call limits)."""

    def rate(scope):
        return ViewRate(requests, period) if scope == tool_calls.ROWS_SCOPE else None

    return patch.object(tool_calls, "view_rate", side_effect=rate)


def _one(ctx, arguments):
    ctx.count_rows(int(arguments.get("rows", 1)))
    return {"record": {"pk": 1}}


def _counts_then_fails(ctx, arguments):
    ctx.count_rows(4)
    raise ToolError("No such records.")


ROWS = {"properties": {"rows": {"type": "integer"}}}
ONE_RECORD = Tool("one_record", "One record", "Reads one record.", _one, input_schema=ROWS, single_record=True)
FAILING = Tool("failing_read", "Failing read", "Counts records, then fails.", _counts_then_fails)


@override_settings(REQUEST_RATE_LIMITS_ENABLED=False)
class RowsBudgetTests(TestCase):
    def setUp(self):
        self.owner = make_admin()
        self.connection = make_connection(self.owner)

    def read(self, rows, *, ago=0, owner=None, connection=None):
        owner = owner or self.owner
        call = McpCallLog.objects.create(
            connection=connection or self.connection,
            actor=owner,
            tool="search_records",
            access="read",
            status=McpCallLog.Status.SUCCESS,
            rows_read=rows,
        )
        McpCallLog.objects.filter(pk=call.pk).update(created_at=NOW - timedelta(seconds=ago))

    def spent(self, requests=5, owner=None):
        with rows_only(requests):
            return read_rows_retry_after((owner or self.owner).pk, now=NOW)

    def test_the_default_is_the_paging_cap_plus_one_page_an_hour(self):
        # A pager spends it on offsets 0 to MAX_OFFSET, so it reaches the "paging stops" note (R2-F-11).
        self.assertEqual(view_rate(tool_calls.ROWS_SCOPE), ViewRate(MAX_OFFSET + MAX_LIMIT, 3600))

    def test_nothing_is_read_from_the_log_when_the_scope_is_off(self):
        self.read(10)
        with patch.object(tool_calls, "view_rate", return_value=None), self.assertNumQueries(0):
            self.assertIsNone(read_rows_retry_after(self.owner.pk, now=NOW))

    def test_records_add_up_over_every_connection_of_the_admin(self):
        self.read(3)
        self.assertIsNone(self.spent())
        self.read(2, connection=make_connection(self.owner))
        self.assertEqual(self.spent(), 3600)
        self.assertIsNone(self.spent(owner=make_admin("other@example.com")))

    def test_the_budget_frees_up_as_the_oldest_reads_leave_the_hour(self):
        self.read(3, ago=3000)
        self.read(2, ago=1000)
        self.read(1, ago=10)
        self.assertEqual(self.spent(), 600)  # without the oldest 3, the 3 records left are under 5
        self.read(4, ago=3601)
        self.assertEqual(self.spent(), 600)

    def test_a_budget_of_zero_waits_a_whole_window(self):
        self.assertEqual(self.spent(requests=0), 3600)


@override_settings(REQUEST_RATE_LIMITS_ENABLED=False)
class RowsBudgetCallTests(RunnerTestCase):
    def setUp(self):
        super().setUp()
        tools = patch.dict(registry._TOOLS, {tool.name: tool for tool in (ONE_RECORD, FAILING)})
        tools.start()
        self.addCleanup(tools.stop)

    def test_a_spent_budget_refuses_only_reads_that_return_records(self):
        with rows_only(5):
            self.assertFalse(self.mcp.call("records", {"rows": 3})["isError"])
            crossing = self.mcp.call("records", {"rows": 3})
            refused = self.mcp.call("records", {"rows": 1})
            one = self.mcp.call("one_record", {"rows": 2})
            echo = self.mcp.call("echo", {"text": "hi"})
            write = self.mcp.call("rename_me", {"name": "Eve"})

        self.assertEqual(len(crossing["structuredContent"]["results"]), 3)  # the read that crosses it still returns
        self.assertTrue(refused["isError"])
        text = refused["content"][0]["text"]
        self.assertIn("This Admin's MCP connections have read their hourly share of records.", text)
        self.assertIn("get_record and get_member still read one record at a time", text)
        self.assertIn("use the export in I2G Admin", text)
        self.assertNotIn("structuredContent", refused)
        refusal = McpCallLog.objects.get(status=McpCallLog.Status.RATE_LIMITED)
        self.assertEqual((refusal.tool, refusal.rows_read), ("records", 0))
        self.assertFalse(one["isError"])  # D-14: one record still reads, and counts
        self.assertEqual(McpCallLog.objects.get(tool="one_record").rows_read, 2)
        self.assertFalse(echo["isError"])
        self.assertFalse(write["isError"])
        self.assertEqual(McpCallLog.objects.get(tool="rename_me").rows_read, 0)

    def test_the_admins_other_connections_share_the_budget(self):
        other = McpTestClient(make_token(make_connection(self.owner)))
        with rows_only(5):
            self.assertFalse(self.mcp.call("records", {"rows": 5})["isError"])
            refused = other.call("records", {"rows": 1})
        self.assertTrue(refused["isError"])
        self.assertIn("hourly share of records", refused["content"][0]["text"])

    def test_each_successful_read_stores_its_records_and_a_failed_one_none(self):
        self.mcp.call("records", {"rows": 4})
        self.assertEqual(self.last_call().rows_read, 4)
        self.assertTrue(self.mcp.call("failing_read")["isError"])
        self.assertEqual((self.last_call().status, self.last_call().rows_read), (McpCallLog.Status.ERROR, 0))


class RowsBudgetMigrationTests(TestCase):
    """Migration 0005 moves the policy row seeded before D-14 to the per-Admin budget; what staff changed stays."""

    def policy(self):
        return RequestRateLimitPolicy.objects.filter(scope=tool_calls.ROWS_SCOPE).values(*MIGRATION.SEEDED).get()

    def test_a_new_database_is_seeded_per_admin(self):
        self.assertEqual(self.policy(), MIGRATION.PER_ADMIN)

    def test_the_old_seed_becomes_per_admin_and_back(self):
        RequestRateLimitPolicy.objects.filter(scope=tool_calls.ROWS_SCOPE).update(**MIGRATION.SEEDED)
        MIGRATION.per_admin_budget(django_apps, None)
        self.assertEqual(self.policy(), MIGRATION.PER_ADMIN)
        MIGRATION.per_connection_budget(django_apps, None)
        self.assertEqual(self.policy(), MIGRATION.SEEDED)

    def test_what_staff_changed_is_kept(self):
        RequestRateLimitPolicy.objects.filter(scope=tool_calls.ROWS_SCOPE).update(
            **{**MIGRATION.SEEDED, "manual_requests": 400, "label": "Records"}
        )
        MIGRATION.per_admin_budget(django_apps, None)
        self.assertEqual(self.policy(), {**MIGRATION.PER_ADMIN, "manual_requests": 400, "label": "Records"})
