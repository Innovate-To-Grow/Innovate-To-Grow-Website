"""The MCP audit trail (call log, recorded changes, approval requests) holds personal data, so the hourly purge deletes
it once it is older than the retention period: 90 days, or ``MCP_AUDIT_RETENTION_DAYS``."""

from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.mcp_server.models import McpApproval, McpCallLog, McpChange, McpConnection
from apps.mcp_server.services.maintenance import NOTHING_PURGED, purge_expired_mcp_records
from apps.mcp_server.services.maintenance.purge import AUDIT_RETENTION_DAYS, retention_days
from apps.mcp_server.tests.helpers import make_admin, make_connection


class RetentionTests(TestCase):
    def setUp(self):
        self.owner = make_admin()
        self.connection = make_connection(self.owner)

    def call_with_change(self, days_ago) -> McpCallLog:
        call = McpCallLog.objects.create(connection=self.connection, actor=self.owner, tool="t", status="success")
        McpChange.objects.create(call=call, operation="update", model_label="authn.member", before=[], after=[])
        McpCallLog.objects.filter(pk=call.pk).update(created_at=timezone.now() - timedelta(days=days_ago))
        return call

    def approval(self, days_ago, call=None) -> McpApproval:
        approval = McpApproval.objects.create(
            connection=self.connection,
            tool="t",
            arguments_hash="0" * 64,
            expires_at=timezone.now(),
            request_call=call,
        )
        McpApproval.objects.filter(pk=approval.pk).update(created_at=timezone.now() - timedelta(days=days_ago))
        return approval

    def test_the_default_period_is_ninety_days(self):
        self.assertEqual((AUDIT_RETENTION_DAYS, retention_days()), (90, 90))

    def test_rows_past_the_retention_go_with_their_changes_and_newer_ones_stay(self):
        old_call, kept_call = self.call_with_change(91), self.call_with_change(89)
        self.approval(91, call=old_call)
        kept_approval = self.approval(89, call=old_call)

        result = purge_expired_mcp_records()

        self.assertEqual(result, {**NOTHING_PURGED, "calls": 1, "changes": 1, "approvals": 1})
        self.assertEqual(list(McpCallLog.objects.all()), [kept_call])
        self.assertEqual(list(McpChange.objects.values_list("call", flat=True)), [kept_call.pk])
        self.assertIn("authn.member", str(McpChange.objects.get()))
        kept_approval.refresh_from_db()
        self.assertIsNone(kept_approval.request_call)  # its call is gone; the request itself is still in retention
        self.assertTrue(McpConnection.objects.filter(pk=self.connection.pk).exists())

    @override_settings(MCP_AUDIT_RETENTION_DAYS=30)
    def test_one_setting_changes_the_period(self):
        self.call_with_change(31)
        self.call_with_change(29)
        out = StringIO()

        call_command("mcp_server_cleanup", stdout=out)

        self.assertEqual(McpCallLog.objects.count(), 1)
        self.assertIn("past the 30-day retention: 1 call(s), 1 change(s) and 0 approval request(s).", out.getvalue())

    @override_settings(MCP_AUDIT_RETENTION_DAYS=0)
    def test_the_period_is_at_least_a_day(self):
        self.call_with_change(0)

        self.assertEqual(retention_days(), 1)
        self.assertEqual(purge_expired_mcp_records()["calls"], 0)
