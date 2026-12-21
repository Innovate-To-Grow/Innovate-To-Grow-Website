"""A queued or sent campaign's progress (R2-F-08): an ``uncertain`` delivery (the provider call ended without a clear
answer, so it may have reached the person) is counted apart from the failed ones, with a note, and an SMS opt-out as
skipped. Also what a status read says when the id belongs to the other channel, or background jobs are off."""

from django.test import override_settings

from apps.mail.models import EmailCampaign, RecipientLog, SmsCampaign, SmsRecipientLog
from apps.mcp_server.services.tools.delivery.campaign_read import UNCERTAIN_NOTE, WRONG_CHANNEL
from apps.mcp_server.services.tools.delivery.common import CAMPAIGN_JOBS_OFF

from .support import DeliveryCase

COUNTS = ("total", "sent", "failed", "uncertain", "skipped")


class CampaignProgressTests(DeliveryCase):
    def status(self, channel, campaign) -> dict:
        return self.ok("get_campaign_status", {"channel": channel, "campaign_id": str(campaign.pk)})

    def test_uncertain_deliveries_are_counted_apart_from_failures_with_a_note(self):
        campaign = EmailCampaign.objects.create(subject="Event", audience_type="manual", status="sending")
        statuses = ["sent", "delivered", "failed", "bounced", "uncertain", "uncertain", "pending"]
        for index, status in enumerate(statuses):
            RecipientLog.objects.create(campaign=campaign, email_address=f"person{index}@example.org", status=status)

        result = self.status("email", campaign)

        self.assertEqual([result[key] for key in COUNTS], [7, 2, 2, 2, 0])
        self.assertEqual(result["note"], UNCERTAIN_NOTE)

    def test_sms_opt_outs_are_skipped_and_there_is_no_note_without_uncertain_deliveries(self):
        campaign = SmsCampaign.objects.create(name="Reminder", message="Hi", audience_type="manual", status="sent")
        for index, status in enumerate(["sent", "opted_out", "failed"]):
            SmsRecipientLog.objects.create(campaign=campaign, phone_number=f"+1202555010{index}", status=status)

        result = self.status("sms", campaign)

        self.assertEqual([result[key] for key in COUNTS], [3, 1, 1, 0, 1])
        self.assertNotIn("note", result)

    def test_without_recipient_logs_the_campaigns_own_totals_stand(self):
        campaign = EmailCampaign.objects.create(
            subject="Old", audience_type="manual", status="sent", total_recipients=5, sent_count=4, failed_count=1
        )

        result = self.status("email", campaign)

        self.assertEqual((result["total"], result["sent"], result["failed"]), (5, 4, 1))
        self.assertNotIn("uncertain", result)

    def test_a_send_missing_an_argument_is_refused(self):
        """The runner refuses an unknown argument; a missing one is still refused by the tool itself."""
        draft = EmailCampaign.objects.create(subject="Event", audience_type="manual", manual_emails="a@example.org")

        message = self.fails("send_email_campaign", {"campaign_id": str(draft.pk), "recipient_count": 1})

        self.assertEqual(message, "Use exactly the fields specified by the tool schema.")

    def test_an_id_from_the_other_channel_says_to_check_the_channel(self):
        sms = SmsCampaign.objects.create(name="Reminder", message="Hi", audience_type="manual")

        self.assertEqual(
            self.fails("get_campaign_status", {"channel": "email", "campaign_id": str(sms.pk)}), WRONG_CHANNEL
        )


@override_settings(BACKGROUND_JOBS_ENABLED=False)
class JobsOffTests(DeliveryCase):
    def test_the_status_and_the_send_give_the_same_reason(self):
        draft = EmailCampaign.objects.create(
            subject="Event", body="Hi", audience_type="manual", manual_emails="first@example.org"
        )

        status = self.ok("get_campaign_status", {"channel": "email", "campaign_id": str(draft.pk)})
        message = self.fails(
            "send_email_campaign", {"campaign_id": str(draft.pk), "recipient_count": 1, "revision": "x"}
        )

        self.assertEqual(status["blocked"], CAMPAIGN_JOBS_OFF)
        self.assertNotIn("send_arguments", status)
        self.assertEqual(message, CAMPAIGN_JOBS_OFF)
