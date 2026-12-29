"""Approval binds the complete set of paused recipients the shared outbox will resume."""

from django.test import SimpleTestCase

from apps.core.models import BackgroundJob
from apps.mail.models import EmailCampaign, RecipientLog, SmsCampaign, SmsRecipientLog
from apps.mcp_server.services.tools.admin.bridge.exposure import DELIVERY_ACTIONS
from apps.mcp_server.tests.admin_tools.delivery.support import DeliveryCase
from apps.mcp_server.tests.helpers import decide

RUN = "run_admin_action"
RESUME = "resume_paused_recipients_action"


def paused_email_campaign(count: int, *, status="partial", subject="Event") -> EmailCampaign:
    campaign = EmailCampaign.objects.create(subject=subject, body="Hi", audience_type="manual", status=status)
    RecipientLog.objects.bulk_create(
        RecipientLog(campaign=campaign, email_address=f"person{index}@example.invalid", status="paused")
        for index in range(count)
    )
    return campaign


def paused_sms_campaign(count: int) -> SmsCampaign:
    campaign = SmsCampaign.objects.create(name="Reminder", message="Hi", audience_type="manual", status="partial")
    SmsRecipientLog.objects.bulk_create(
        SmsRecipientLog(campaign=campaign, phone_number=f"+447700900{index:03d}", status="paused")
        for index in range(count)
    )
    return campaign


def resume(model: str, *campaigns) -> dict:
    return {"model": model, "action": RESUME, "pks": [str(campaign.pk) for campaign in campaigns]}


class ResumeAudienceTests(DeliveryCase):
    def test_email_resumes_all_501_recipients_after_one_approval(self):
        campaign = paused_email_campaign(501)
        arguments = resume("mail.EmailCampaign", campaign)

        first = self.ok(RUN, arguments)
        self.assertEqual(first["status"], "approval_required")
        self.assertEqual(first["preview"]["paused_recipients"], 501)
        self.assertFalse(BackgroundJob.objects.exists())
        decide(first, self.admin)
        result = self.ok(RUN, arguments)

        self.assertIn("Resumed 501 paused recipient(s)", result["messages"][0]["message"])
        self.assertEqual(BackgroundJob.objects.filter(kind="mail.email_recipient").count(), 501)
        self.assertFalse(RecipientLog.objects.filter(status="paused").exists())

    def test_approved_resume_refuses_different_recipients_even_when_the_count_is_unchanged(self):
        campaign = paused_email_campaign(2)
        arguments = resume("mail.EmailCampaign", campaign)
        decide(self.ok(RUN, arguments), self.admin)
        RecipientLog.objects.filter(campaign=campaign, email_address="person0@example.invalid").update(
            email_address="later@example.invalid"
        )

        message = self.fails(RUN, arguments)

        self.assertIn("The reviewed data changed", message)
        self.assertFalse(BackgroundJob.objects.exists())
        self.assertEqual(RecipientLog.objects.filter(status="paused").count(), 2)

    def test_resume_counts_across_campaigns_and_leaves_out_one_that_is_still_sending(self):
        first = paused_email_campaign(2, subject="One")
        second = paused_email_campaign(2, subject="Two")
        busy = paused_email_campaign(9, status="sending", subject="Busy")

        preview, result = self.approved(RUN, resume("mail.EmailCampaign", first, second, busy))

        self.assertEqual(preview["paused_recipients"], 4)
        self.assertIn("Resumed 4 paused recipient(s)", result["messages"][0]["message"])
        self.assertEqual(BackgroundJob.objects.filter(kind="mail.email_recipient").count(), 4)
        self.assertEqual(RecipientLog.objects.filter(campaign=busy, status="paused").count(), 9)

    def test_sms_resumes_all_501_recipients_after_one_approval(self):
        campaign = paused_sms_campaign(501)

        preview, result = self.approved(RUN, resume("mail.SmsCampaign", campaign))

        self.assertEqual(preview["paused_recipients"], 501)
        self.assertIn("Resumed 501 paused recipient(s)", result["messages"][0]["message"])
        self.assertEqual(BackgroundJob.objects.filter(kind="mail.sms_recipient").count(), 501)


class ResumingActionsGuardTests(SimpleTestCase):
    def test_every_delivery_action_the_bridge_offers_has_an_audience_review(self):
        self.assertEqual(DELIVERY_ACTIONS, {("mail.emailcampaign", RESUME), ("mail.smscampaign", RESUME)})
