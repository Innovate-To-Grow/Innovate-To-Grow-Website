from unittest.mock import patch

from apps.core.models import OutboundEmail
from apps.core.tests.services.email_monitoring.helpers import make_attempt, make_bounce, make_email
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.services.tools.delivery.monitoring import SCAN_FIELDS
from apps.mcp_server.tests.admin_tools.support import AdminToolTestCase

TOOL = "get_email_monitoring_summary"
REQUEST_ID = "8a1b2c3d-1111-2222-3333-444455556666"


class MonitoringSummaryTests(AdminToolTestCase):
    access_level = "read"

    def test_the_overview_figures_without_addresses_or_message_text(self):
        make_attempt(make_email(recipient="ada@example.com"))
        failed = make_email(recipient="ben@example.com", status=OutboundEmail.Status.FAILED)
        make_attempt(
            failed,
            outcome="permanent",
            http_status=403,
            error_kind="forbidden",
            error_code="ErrorAccessDenied",
            error_message="Mailbox ben@example.com may not send",
            request_id=REQUEST_ID,
        )
        make_email(provider="ses", recipient="cy@example.com")
        make_bounce(recipient="ada@example.com")
        data = self.ok(TOOL)
        messages = data["messages"]
        self.assertEqual((messages["total"], messages["accepted"], messages["failed"]), (3, 2, 1))
        self.assertEqual((data["attempts"]["total"], data["attempts"]["failed"]), (2, 1))
        self.assertEqual(data["bounces"]["total"], 1)
        latest = data["latest_error"]
        self.assertEqual(set(latest), {"at", "category", "kind", "code", "http_status"})
        self.assertEqual((latest["http_status"], latest["code"]), (403, "ErrorAccessDenied"))
        self.assertEqual(latest["category"], "Broadcast campaign")
        self.assertEqual(data["range"]["label"], "Last 7 days")
        self.assertEqual(data["range"]["provider"], "All providers")
        self.assertTrue(data["dashboard_url"].endswith("/admin/mail/email-monitoring/"))
        monitoring = data["monitoring"]
        self.assertIsNotNone(monitoring["began"])
        scan_fields = {*SCAN_FIELDS, "last_success_at", "consecutive_failures"}
        self.assertEqual(set(monitoring["bounce_processing"]), scan_fields)
        self.assertIsInstance(data["send_rate"], str)
        for private in ("@", REQUEST_ID, "may not send", "Hello"):
            self.assertNotIn(private, str(data))
        self.assertEqual(McpCallLog.objects.latest("created_at").reversibility, McpCallLog.Reversibility.NONE)

    def test_a_range_and_a_provider(self):
        make_email(provider="graph")
        make_email(provider="ses")
        ses = self.ok(TOOL, {"range": "24h", "provider": "ses"})
        self.assertEqual((ses["messages"]["total"], ses["range"]["provider"]), (1, "Amazon SES"))
        self.assertEqual(ses["range"]["label"], "Last 24 hours")
        self.assertIsNone(ses["latest_error"])
        past = self.ok(TOOL, {"range": "custom", "start": "2025-01-01", "end": "2025-01-31"})
        self.assertEqual(past["range"]["label"], "Jan 01, 2025 – Jan 31, 2025")
        self.assertEqual(past["messages"]["total"], 0)
        self.assertIsNone(past["messages"]["api_success_rate"])

    def test_argument_and_range_errors(self):
        for arguments, message in (
            ({"range": "90d"}, "'range' is one of 24h, 7d, 30d, custom"),
            ({"provider": "postmark"}, "'provider' one of graph, ses, smtp, gmail"),
            ({"range": 7}, "'range' is one of"),
            ({"days": 7}, "Unknown arguments: days."),
            ({"range": "custom"}, "Enter a start and an end date for a custom range."),
            ({"range": "custom", "start": "2025-02-30", "end": "2025-03-01"}, "Enter real calendar dates"),
            ({"range": "custom", "start": "2025-03-02", "end": "2025-03-01"}, "ends before it starts"),
            ({"range": "custom", "start": "2023-01-01", "end": "2025-01-01"}, "at most 366 days"),
        ):
            with self.subTest(arguments=arguments):
                self.assertIn(message, self.fails(TOOL, arguments))

    def test_needs_the_admins_mail_access(self):
        with patch("apps.mcp_server.services.tools.delivery.monitoring.user_can_access_app", return_value=False):
            self.assertIn("does not allow you to view Email Monitoring", self.fails(TOOL))
