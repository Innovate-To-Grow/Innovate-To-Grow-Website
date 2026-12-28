"""The resume cap remains configurable, while initial campaigns queue the entire reviewed audience."""

from urllib.parse import urlsplit

from django.conf import settings
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from apps.core.models import BackgroundJob
from apps.mail.models import BouncedAddress, EmailCampaign, RecipientLog, SmsCampaign, SmsRecipientLog
from apps.mcp_server.models import McpApproval
from apps.mcp_server.services.limits.recipients import DEFAULT_MAX_CAMPAIGN_RECIPIENTS, max_campaign_recipients
from apps.mcp_server.tests.admin_tools.delivery.support import DeliveryCase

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


@override_settings(MCP_MAX_CAMPAIGN_RECIPIENTS=2, ADMIN_REQUIRE_CONFIRMATION=True)
class LargeBroadcastTests(DeliveryCase):
    def test_email_queues_all_501_eligible_recipients_after_one_typed_approval(self):
        draft = EmailCampaign.objects.create(
            name="Fixture email",
            subject="Event",
            body="Register today",
            audience_type="manual",
            manual_emails=emails(502),
        )
        BouncedAddress.objects.create(address="person0@example.org", suppressed_at=timezone.now())
        target = {"channel": "email", "campaign_id": str(draft.pk)}
        status = self.ok(STATUS, target)
        self.assertEqual((status["audience_total"], status["total"], status["skipped"]), (502, 501, 1))
        arguments = status["send_arguments"]
        proposal = self.ok("send_email_campaign", arguments)
        row = McpApproval.objects.get(pk=proposal["approval_id"])
        self.assertEqual(
            tuple(proposal["preview"][key] for key in ("audience_total", "recipient_count", "skipped")),
            (502, 501, 1),
        )
        self.assertFalse(BackgroundJob.objects.exists())
        self.client.force_login(self.admin)
        path = urlsplit(proposal["approval_url"]).path
        review = self.client.get(path)
        self.assertContains(review, "Audience total")
        self.assertContains(review, "502")
        self.client.post(path, {"decision": "approve", "confirmation_word": "approve"})
        row.refresh_from_db()
        self.assertEqual(row.status, McpApproval.Status.PENDING)
        self.client.post(path, {"decision": "approve", "confirmation_word": draft.name})
        self.assertEqual(self.ok("send_email_campaign", arguments)["total"], 501)
        self.assertEqual(RecipientLog.objects.filter(campaign=draft).count(), 501)
        self.assertEqual(BackgroundJob.objects.filter(kind="mail.email_recipient").count(), 501)
        self.assertEqual(self.ok(STATUS, target)["total"], 501)
        self.assertIn("Only drafts", self.fails("send_email_campaign", arguments))
        self.assertEqual(McpApproval.objects.count(), 1)

    def test_sms_queues_the_whole_audience_through_the_same_outbox(self):
        draft = SmsCampaign.objects.create(
            name="Reminder", message="Reminder", audience_type="manual", manual_phones=phones(501)
        )
        status = self.ok(STATUS, {"channel": "sms", "campaign_id": str(draft.pk)})
        self.assertEqual(self.assert_queued("send_sms_campaign", status["send_arguments"])["total"], 501)
        self.assertEqual(SmsRecipientLog.objects.filter(campaign=draft).count(), 501)
        self.assertEqual(BackgroundJob.objects.filter(kind="mail.sms_recipient").count(), 501)
