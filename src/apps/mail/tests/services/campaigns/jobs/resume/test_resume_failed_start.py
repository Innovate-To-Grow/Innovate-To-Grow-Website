"""A failed in-process "Resume paused recipients" must leave the recipients paused, so staff can resume again."""

from unittest.mock import patch

from django.test import TestCase, override_settings

from apps.mail.models import EmailCampaign, RecipientLog
from apps.mail.services.campaign.dispatch import aggregate_email_campaign, resume_paused_email_recipients
from apps.mail.services.campaign.dispatch.resume import _run_paused_email


@override_settings(BACKGROUND_JOBS_ENABLED=False)
class ResumeFailureTests(TestCase):
    def setUp(self):
        self.campaign = EmailCampaign.objects.create(subject="Hi", body="<p>x</p>", audience_type="manual")
        RecipientLog.objects.create(campaign=self.campaign, email_address="sent@example.com", status="sent")
        self.paused = RecipientLog.objects.create(
            campaign=self.campaign, email_address="paused@example.com", status="paused"
        )
        aggregate_email_campaign(self.campaign.pk)

    def test_a_failed_start_can_be_resumed_again(self):
        target = "apps.mail.services.campaign.dispatch.resume.start_in_process_task"
        with patch(target, side_effect=RuntimeError("x")), self.assertRaises(RuntimeError):
            resume_paused_email_recipients(self.campaign)
        self.campaign.refresh_from_db()
        self.assertNotIn(self.campaign.status, ("sending", "queued"))
        self.paused.refresh_from_db()
        self.assertEqual(self.paused.status, "paused")
        with patch(target):
            self.assertEqual(resume_paused_email_recipients(self.campaign), 1)

    def test_a_crashed_runner_leaves_recipients_paused(self):
        RecipientLog.objects.filter(pk=self.paused.pk).update(status="pending")
        with patch("apps.mail.services.campaign.send.runner.send_to_recipients", side_effect=RuntimeError("x")):
            with self.assertRaises(RuntimeError):
                _run_paused_email(self.campaign.pk)
        self.paused.refresh_from_db()
        self.assertEqual(self.paused.status, "paused")
        self.campaign.refresh_from_db()
        self.assertNotIn(self.campaign.status, ("sending", "queued"))
