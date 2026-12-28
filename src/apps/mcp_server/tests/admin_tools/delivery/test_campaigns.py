from unittest.mock import patch

from django.contrib import admin
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from apps.core.models import BackgroundJob
from apps.mail.models import (
    BouncedAddress,
    EmailCampaign,
    RecipientLog,
    SmsCampaign,
    SmsConfig,
    SmsOptOut,
    SmsRecipientLog,
)
from apps.mail.services.campaign.content.preview import HTML_MARKER
from apps.mcp_server.models import McpApproval, McpCallLog
from apps.mcp_server.services.tools.core.approvals import ADMIN_REVIEW, DECISION_URL
from apps.mcp_server.tests.helpers import decide

from .support import DeliveryCase


class CampaignTests(DeliveryCase):
    def setUp(self):
        super().setUp()
        self.draft = EmailCampaign.objects.create(
            subject="Event",
            body="Register today",
            audience_type="manual",
            manual_emails="first@example.org\nsecond@example.org",
        )
        self.target = {"channel": "email", "campaign_id": str(self.draft.pk)}

    def status(self):
        return self.ok("get_campaign_status", self.target)

    @override_settings(ADMIN_REQUIRE_CONFIRMATION=True)
    def test_complete_review_is_frozen_and_only_the_excerpt_leaves_admin(self):
        body = HTML_MARKER + "<p>" + ("Long message " * 50) + "Only the reviewer sees this tail.</p>"
        body += '<img src="https://example.org/tracker" onerror="alert(1)">'
        EmailCampaign.objects.filter(pk=self.draft.pk).update(name="Fall Gala", body=body)
        args = self.status()["send_arguments"]
        request = self.ok("send_email_campaign", args)
        preview = request["preview"]
        self.assertTrue(preview["content_truncated"])
        self.assertLessEqual(len(preview["content"]), 400)
        self.assertNotIn(ADMIN_REVIEW, preview)
        self.assertNotIn("this tail", str(self.ok("send_email_campaign", args)))
        self.assertNotIn("this tail", str(list(McpCallLog.objects.values_list("result_summary"))))
        EmailCampaign.objects.filter(pk=self.draft.pk).update(body="Later draft")
        self.client.force_login(self.admin)
        url = reverse(DECISION_URL, args=[request["approval_id"]])
        page = self.client.get(url)
        self.assertContains(page, f'href="{preview["review_in_admin"]}"')
        for text in ("Send email campaign", "2 recipients", "Fall Gala", "this tail", "View HTML source"):
            self.assertContains(page, text)
        for text in ("Later draft", ADMIN_REVIEW, '<img src="https://example.org/tracker"', "first@example.org"):
            self.assertNotContains(page, text)
        self.client.post(url, {"decision": "approve", "confirmation_word": "approve"})
        self.assertTrue(McpApproval.objects.get().is_open)
        self.assertFalse(BackgroundJob.objects.exists())

    def test_read_then_send_once_with_bulk_holds(self):
        BouncedAddress.objects.create(address="second@example.org", suppressed_at=timezone.now())
        status = self.status()
        self.assertEqual((status["total"], status["skipped"]), (1, 1))
        self.assertNotIn("example.org", str(status))
        self.assertFalse(BackgroundJob.objects.exists())
        args = status["send_arguments"]
        self.assert_queued("send_email_campaign", args)
        self.draft.refresh_from_db()
        self.assertEqual((self.draft.status, self.draft.sent_by), ("queued", self.admin))
        self.assertEqual(RecipientLog.objects.get().email_address, "first@example.org")
        self.assertEqual(BackgroundJob.objects.get().kind, "mail.email_recipient")
        self.assertEqual((self.preview["recipient_count"], self.preview["skipped"]), (1, 1))
        self.assertNotIn("example.org", str(self.preview))
        self.assertTrue(self.preview["content"].startswith("Event\nRegister today"))
        self.assertIn(str(self.draft.pk), self.preview["review_in_admin"])
        self.assertNotIn("send_arguments", self.status())
        self.assertIn("Only drafts", self.fails("send_email_campaign", args))
        self.assertEqual(BackgroundJob.objects.count(), 1)
        self.assertNotIn("example.org", str(list(McpCallLog.objects.values_list("result_summary"))))

    def test_same_size_replacement_audience_and_content_edits_require_fresh_status(self):
        args = self.status()["send_arguments"]
        EmailCampaign.objects.filter(pk=self.draft.pk).update(body="Different body")
        self.assertIn("changed", self.fails("send_email_campaign", args))
        hold = BouncedAddress.objects.create(address="first@example.org", suppressed_at=timezone.now())
        args = self.status()["send_arguments"]
        hold.address = "second@example.org"
        hold.save()
        self.assertIn("changed", self.fails("send_email_campaign", args))
        self.assertFalse(RecipientLog.objects.exists())

    def test_a_change_between_request_and_approved_call_is_refused(self):
        args = self.status()["send_arguments"]
        decide(self.ok("send_email_campaign", args), self.admin)
        EmailCampaign.objects.filter(pk=self.draft.pk).update(body="Edited after the Admin approved")
        self.assertIn("changed", self.fails("send_email_campaign", args))
        self.assertFalse(RecipientLog.objects.exists())
        self.assertFalse(BackgroundJob.objects.exists())

    def test_review_cannot_override_a_changed_audience_status_or_removed_campaign(self):
        args = self.status()["send_arguments"]
        decide(self.ok("send_email_campaign", args), self.admin)
        rows = EmailCampaign.objects.filter(pk=self.draft.pk)
        BouncedAddress.objects.create(address="first@example.org", suppressed_at=timezone.now())
        self.assertIn("count", self.fails("send_email_campaign", args))
        rows.update(status="sent")
        self.assertIn("Only drafts", self.fails("send_email_campaign", args))
        rows.delete()
        self.assertIn("not found", self.fails("send_email_campaign", args))
        self.assertFalse(RecipientLog.objects.exists())
        self.assertFalse(BackgroundJob.objects.exists())

    def test_a_denied_send_is_refused_and_an_approval_is_used_once(self):
        args = self.status()["send_arguments"]
        decide(self.ok("send_email_campaign", args), self.admin, approve=False)
        self.assertIn("denied", self.fails("send_email_campaign", args))
        self.assertFalse(BackgroundJob.objects.exists())
        McpApproval.objects.all().delete()
        self.assert_queued("send_email_campaign", args)
        jobs = BackgroundJob.objects.count()
        self.assertIn("Only drafts", self.fails("send_email_campaign", args))
        self.assertEqual(BackgroundJob.objects.count(), jobs)

    def test_a_view_only_owner_files_no_approval_request(self):
        args = self.status()["send_arguments"]
        with patch.object(admin.site._registry[EmailCampaign], "has_change_permission", return_value=False):
            self.assertIn("does not allow", self.fails("send_email_campaign", args))
        self.assertFalse(McpApproval.objects.exists())

    def test_wrong_count_empty_audience_and_malformed_input(self):
        args = self.status()["send_arguments"]
        for invalid in (False, True, 1, "2"):
            self.assertIn("count", self.fails("send_email_campaign", {**args, "recipient_count": invalid}))
        EmailCampaign.objects.filter(pk=self.draft.pk).update(audience_type="selected_members")
        self.assertIn("No eligible", self.status()["blocked"])
        self.assertIn("No eligible", self.fails("send_email_campaign", args))
        self.assertIn("email or sms", self.fails("get_campaign_status", {"channel": []}))
        self.assertFalse(BackgroundJob.objects.exists())

    def test_logging_failure_rolls_back_queue_and_campaign(self):
        args = self.status()["send_arguments"]
        with (
            patch("django.contrib.admin.ModelAdmin.log_change", side_effect=RuntimeError),
            self.assertLogs("apps.mcp_server.services.tools.core.runner", level="ERROR"),
        ):
            self.assertIn("internal error", self.approved_fails("send_email_campaign", args))
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.status, "draft")
        self.assertFalse(RecipientLog.objects.exists())
        self.assertFalse(BackgroundJob.objects.exists())


class SmsTests(DeliveryCase):
    def setUp(self):
        super().setUp()
        self.draft = SmsCampaign.objects.create(
            name="Reminder", message="Reminder", audience_type="manual", manual_phones="+12025550100\n+12025550101"
        )
        self.target = {"channel": "sms", "campaign_id": str(self.draft.pk)}

    @override_settings(SMS_QUIET_HOURS_ENFORCED=True)
    def test_opt_out_and_quiet_hours(self):
        SmsOptOut.objects.create(phone_number="+12025550100", opted_out_at=timezone.now())
        until = timezone.now() + timezone.timedelta(hours=2)
        with patch("apps.mail.services.sms.policy.quiet_hours.held_until", return_value=until):
            status = self.ok("get_campaign_status", self.target)
            self.assertEqual((status["total"], status["skipped"]), (1, 1))
            self.assertEqual(status["held_until"], str(until))
            self.assertNotIn("+1202", str(status))
            self.assert_queued("send_sms_campaign", status["send_arguments"])
        self.assertEqual(self.preview["held_until"], str(until))
        self.assertNotIn("+1202", str(self.preview))
        self.assertEqual(SmsRecipientLog.objects.get().phone_number, "+12025550101")
        self.assertEqual(BackgroundJob.objects.get().available_at, until)

    def test_disabled_links_are_refused_without_logging_phone_numbers(self):
        args = self.ok("get_campaign_status", self.target)["send_arguments"]
        decide(self.ok("send_sms_campaign", args), self.admin)
        SmsConfig.objects.create(links_enabled=False)
        SmsCampaign.objects.filter(pk=self.draft.pk).update(message="Click {{login_link}}")
        blocked = self.ok("get_campaign_status", self.target)["blocked"]
        # The SMS policy's own reason, not a guess between retry and link settings (F-23).
        self.assertIn("This SMS campaign cannot be sent: Links in SMS are turned off", blocked)
        self.assertNotIn("retry", blocked)
        message = self.fails("send_sms_campaign", args)
        self.assertIn("cannot be queued", message)
        self.assertNotIn("+1202", message)
        self.assertFalse(BackgroundJob.objects.exists())
