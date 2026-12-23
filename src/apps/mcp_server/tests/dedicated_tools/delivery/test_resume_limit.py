"""Resuming paused recipients queues messages too, so it keeps to the same per-call recipient limit as a campaign send:
the count is in the approval preview, a larger resume is refused before any approval, and every other action is left
alone. A guard fails when a new delivery action is offered without being covered here."""

from django.test import SimpleTestCase, override_settings

from apps.core.models import BackgroundJob
from apps.mail.models import EmailCampaign, RecipientLog, SmsCampaign, SmsRecipientLog
from apps.mcp_server.models import McpApproval
from apps.mcp_server.services.limits import recipients
from apps.mcp_server.services.tools.admin.bridge.exposure import DELIVERY_ACTIONS
from apps.mcp_server.tests.admin_tools.delivery.support import DeliveryCase
from apps.mcp_server.tests.helpers import decide

RUN = "run_admin_action"
RESUME = "resume_paused_recipients_action"


def limit(count):
    return override_settings(MCP_MAX_CAMPAIGN_RECIPIENTS=count)


def paused_email_campaign(count: int, *, status="partial", subject="Event") -> EmailCampaign:
    campaign = EmailCampaign.objects.create(subject=subject, body="Hi", audience_type="manual", status=status)
    for index in range(count):
        RecipientLog.objects.create(campaign=campaign, email_address=f"person{index}@example.org", status="paused")
    return campaign


def paused_sms_campaign(count: int, *, status="partial") -> SmsCampaign:
    campaign = SmsCampaign.objects.create(name="Reminder", message="Hi", audience_type="manual", status=status)
    for index in range(count):
        SmsRecipientLog.objects.create(campaign=campaign, phone_number=f"+1202555{100 + index:04d}", status="paused")
    return campaign


def resume(model: str, *campaigns, action=RESUME) -> dict:
    return {"model": model, "action": action, "pks": [str(campaign.pk) for campaign in campaigns]}


class ResumeLimitTests(DeliveryCase):
    def test_resuming_more_than_the_limit_is_refused_before_an_approval_is_requested(self):
        campaign = paused_email_campaign(4)

        with limit(3):
            message = self.fails(RUN, resume("mail.EmailCampaign", campaign))

        self.assertIn("Resuming would queue 4 paused recipients, more than one call over MCP may queue (3)", message)
        self.assertIn("Resume them in I2G Admin", message)
        self.assertFalse(McpApproval.objects.exists())
        self.assertFalse(BackgroundJob.objects.exists())
        self.assertEqual(RecipientLog.objects.filter(status="paused").count(), 4)

    def test_resuming_within_the_limit_shows_the_count_and_queues_after_the_approval(self):
        campaign = paused_email_campaign(3)
        arguments = resume("mail.EmailCampaign", campaign)

        with limit(3):
            first = self.ok(RUN, arguments)
            self.assertEqual(first["status"], "approval_required")
            self.assertEqual((first["preview"]["paused_recipients"], first["preview"]["recipient_limit"]), (3, 3))
            self.assertFalse(BackgroundJob.objects.exists())
            decide(first, self.admin)
            result = self.ok(RUN, arguments)

        self.assertIn("Resumed 3 paused recipient(s)", result["messages"][0]["message"])
        self.assertEqual(BackgroundJob.objects.filter(kind="mail.email_recipient").count(), 3)
        self.assertFalse(RecipientLog.objects.filter(status="paused").exists())

    def test_an_approved_resume_is_refused_when_more_recipients_were_paused_since(self):
        campaign = paused_email_campaign(2)
        arguments = resume("mail.EmailCampaign", campaign)
        with limit(2):
            decide(self.ok(RUN, arguments), self.admin)
            RecipientLog.objects.create(campaign=campaign, email_address="later@example.org", status="paused")

            message = self.fails(RUN, arguments)

        self.assertIn("queue 3 paused recipients", message)
        self.assertEqual(McpApproval.objects.get().status, McpApproval.Status.APPROVED)
        self.assertFalse(BackgroundJob.objects.exists())
        self.assertEqual(RecipientLog.objects.filter(status="paused").count(), 3)

    def test_the_limit_counts_across_campaigns_and_leaves_out_one_that_is_still_sending(self):
        first, second = paused_email_campaign(2, subject="One"), paused_email_campaign(2, subject="Two")
        busy = paused_email_campaign(9, status="sending", subject="Busy")

        with limit(3):
            self.assertIn("queue 4 paused recipients", self.fails(RUN, resume("mail.EmailCampaign", first, second)))
        with limit(4):
            # The action leaves a campaign that is still sending alone, so its paused recipients do not count.
            preview, result = self.approved(RUN, resume("mail.EmailCampaign", first, second, busy))

        self.assertEqual(preview["paused_recipients"], 4)
        self.assertIn("Resumed 4 paused recipient(s)", result["messages"][0]["message"])
        self.assertEqual(BackgroundJob.objects.filter(kind="mail.email_recipient").count(), 4)
        self.assertEqual(RecipientLog.objects.filter(campaign=busy, status="paused").count(), 9)

    def test_sms_campaigns_follow_the_same_limit(self):
        campaign = paused_sms_campaign(3)
        arguments = resume("mail.SmsCampaign", campaign)

        with limit(2):
            message = self.fails(RUN, arguments)
        with limit(3):
            preview, result = self.approved(RUN, arguments)

        self.assertIn("Resuming would queue 3 paused recipients", message)
        self.assertEqual((preview["paused_recipients"], preview["recipient_limit"]), (3, 3))
        self.assertIn("Resumed 3 paused recipient(s)", result["messages"][0]["message"])
        self.assertEqual(BackgroundJob.objects.filter(kind="mail.sms_recipient").count(), 3)

    def test_other_actions_are_not_counted(self):
        campaign = paused_email_campaign(4)
        pk, model = str(campaign.pk), EmailCampaign

        with limit(1):
            result = self.ok(RUN, resume("mail.EmailCampaign", campaign, action="duplicate_campaigns_action"))

        self.assertEqual(result["affected"], 1)
        self.assertIsNone(recipients.paused_to_resume(model, "duplicate_campaigns_action", [pk]))
        self.assertIsNone(recipients.resume_refusal(model, "duplicate_campaigns_action", [pk]))
        self.assertEqual(recipients.resume_preview(model, "duplicate_campaigns_action", [pk]), {})


class ResumingActionsGuardTests(SimpleTestCase):
    def test_every_delivery_action_the_bridge_offers_is_one_the_limit_covers(self):
        """A new admin action that delivers messages must be added to ``RESUMING_ACTIONS`` (or the limit widened to
        it) before MCP offers it, so no delivery path is left without a cap."""
        self.assertEqual(set(recipients.RESUMING_ACTIONS), set(DELIVERY_ACTIONS))
