"""The most recipients one campaign send over MCP may queue: the status blocks a larger audience, the send is refused
before an Admin is asked to approve it, and again when the approved call queues, against the audience as it is then.
Nothing is cut to fit, and the limit is one setting."""

from django.conf import settings
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from apps.core.models import BackgroundJob
from apps.mail.models import BouncedAddress, EmailCampaign, RecipientLog, SmsCampaign, SmsRecipientLog
from apps.mcp_server.models import McpApproval
from apps.mcp_server.services.limits.recipients import DEFAULT_MAX_CAMPAIGN_RECIPIENTS, max_campaign_recipients
from apps.mcp_server.tests.admin_tools.delivery.support import DeliveryCase
from apps.mcp_server.tests.helpers import decide

STATUS = "get_campaign_status"


def limit(count):
    return override_settings(MCP_MAX_CAMPAIGN_RECIPIENTS=count)


def emails(count: int) -> str:
    return "\n".join(f"person{index}@example.org" for index in range(count))


def phones(count: int) -> str:
    return "\n".join(f"+1202555{100 + index:04d}" for index in range(count))


class RecipientLimitSettingTests(SimpleTestCase):
    def test_it_is_500_when_the_setting_is_absent(self):
        with limit(1):
            del settings.MCP_MAX_CAMPAIGN_RECIPIENTS
            self.assertEqual(max_campaign_recipients(), 500)
        self.assertEqual(DEFAULT_MAX_CAMPAIGN_RECIPIENTS, 500)

    def test_a_whole_number_above_zero_is_used(self):
        for configured, expected in ((25, 25), ("40", 40), (1, 1)):
            with self.subTest(configured=configured), limit(configured):
                self.assertEqual(max_campaign_recipients(), expected)

    def test_anything_else_is_ignored_and_never_lifts_the_limit(self):
        for configured in (0, -5, None, "", "many", [3], {}):
            with self.subTest(configured=configured), limit(configured):
                self.assertEqual(max_campaign_recipients(), DEFAULT_MAX_CAMPAIGN_RECIPIENTS)


class EmailRecipientLimitTests(DeliveryCase):
    def setUp(self):
        super().setUp()
        self.draft = EmailCampaign.objects.create(
            subject="Event", body="Register today", audience_type="manual", manual_emails=emails(3)
        )
        self.target = {"channel": "email", "campaign_id": str(self.draft.pk)}

    def send_arguments(self, allowed: int) -> dict:
        """The arguments the status gives while the limit still allows ``allowed`` recipients."""
        with limit(allowed):
            return self.ok(STATUS, self.target)["send_arguments"]

    def assert_nothing_queued(self):
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.status, "draft")
        self.assertFalse(RecipientLog.objects.exists())
        self.assertFalse(BackgroundJob.objects.exists())

    def test_a_larger_audience_is_blocked_in_the_status_with_the_limit_and_no_send_arguments(self):
        with limit(2):
            status = self.ok(STATUS, self.target)

        self.assertEqual((status["total"], status["recipient_limit"]), (3, 2))
        self.assertNotIn("send_arguments", status)
        self.assertIn("3 eligible recipients, more than one send over MCP may queue (2)", status["blocked"])
        self.assertIn("Send the campaign in I2G Admin", status["blocked"])
        self.assertNotIn("example.org", str(status))

    def test_a_send_over_the_limit_is_refused_before_an_approval_is_requested(self):
        args = self.send_arguments(3)

        with limit(2):
            message = self.fails("send_email_campaign", args)

        self.assertIn("3 eligible recipients, more than one send over MCP may queue (2)", message)
        self.assertFalse(McpApproval.objects.exists())
        self.assert_nothing_queued()

    def test_an_approved_send_is_refused_when_the_limit_fell_and_keeps_its_approval(self):
        args = self.send_arguments(3)
        with limit(3):
            decide(self.ok("send_email_campaign", args), self.admin)

        with limit(2):
            message = self.fails("send_email_campaign", args)

        self.assertIn("(2)", message)
        self.assertEqual(McpApproval.objects.get().status, McpApproval.Status.APPROVED)
        self.assert_nothing_queued()
        with limit(3):
            self.assertEqual(self.ok("send_email_campaign", args)["status"], "queued")
        self.assertEqual(RecipientLog.objects.count(), 3)

    def test_an_audience_that_grew_past_the_limit_after_the_approval_is_refused_for_the_limit(self):
        EmailCampaign.objects.filter(pk=self.draft.pk).update(manual_emails=emails(2))
        with limit(2):
            args = self.ok(STATUS, self.target)["send_arguments"]
            decide(self.ok("send_email_campaign", args), self.admin)
            EmailCampaign.objects.filter(pk=self.draft.pk).update(manual_emails=emails(3))

            message = self.fails("send_email_campaign", args)

        self.assertIn("3 eligible recipients", message)
        self.assert_nothing_queued()

    def test_an_audience_exactly_at_the_limit_is_sent_whole(self):
        EmailCampaign.objects.filter(pk=self.draft.pk).update(manual_emails=emails(2))

        with limit(2):
            status = self.ok(STATUS, self.target)
            self.assertNotIn("blocked", status)
            self.assert_queued("send_email_campaign", status["send_arguments"])

        self.assertEqual(RecipientLog.objects.count(), 2)
        self.assertEqual(BackgroundJob.objects.filter(kind="mail.email_recipient").count(), 2)

    def test_only_eligible_recipients_count_against_the_limit(self):
        BouncedAddress.objects.create(address="person0@example.org", suppressed_at=timezone.now())

        with limit(2):
            status = self.ok(STATUS, self.target)

        self.assertEqual((status["total"], status["skipped"]), (2, 1))
        self.assertNotIn("blocked", status)
        self.assertIn("send_arguments", status)


class SmsRecipientLimitTests(DeliveryCase):
    def setUp(self):
        super().setUp()
        self.draft = SmsCampaign.objects.create(
            name="Reminder", message="Reminder", audience_type="manual", manual_phones=phones(3)
        )
        self.target = {"channel": "sms", "campaign_id": str(self.draft.pk)}

    def test_a_larger_audience_is_blocked_and_a_send_over_the_limit_is_refused_before_any_approval(self):
        with limit(3):
            args = self.ok(STATUS, self.target)["send_arguments"]

        with limit(2):
            status = self.ok(STATUS, self.target)
            message = self.fails("send_sms_campaign", args)

        self.assertEqual((status["total"], status["recipient_limit"]), (3, 2))
        self.assertNotIn("send_arguments", status)
        self.assertIn("3 eligible recipients, more than one send over MCP may queue (2)", status["blocked"])
        self.assertEqual(message, status["blocked"])
        self.assertNotIn("+1202", message)
        self.assertFalse(McpApproval.objects.exists())
        self.assertFalse(BackgroundJob.objects.exists())

    def test_an_audience_exactly_at_the_limit_is_sent_whole(self):
        SmsCampaign.objects.filter(pk=self.draft.pk).update(manual_phones=phones(2))

        with limit(2):
            status = self.ok(STATUS, self.target)
            self.assert_queued("send_sms_campaign", status["send_arguments"])

        self.assertEqual(SmsRecipientLog.objects.count(), 2)
        self.assertEqual(BackgroundJob.objects.filter(kind="mail.sms_recipient").count(), 2)
