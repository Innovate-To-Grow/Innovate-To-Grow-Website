"""'Resume paused recipients' when something goes wrong: a busy campaign, a runner that cannot start or crashes.

The failure reaches the caller and the server log, and only the paused recipients were handed to the runner.
"""

from unittest.mock import patch

from django.test import TestCase, override_settings

from apps.core.models import BackgroundJob
from apps.mail.models import EmailCampaign, RecipientLog, SmsCampaign, SmsRecipientLog
from apps.mail.services.campaign.dispatch import (
    aggregate_email_campaign,
    resume_paused_email_recipients,
    resume_paused_sms_recipients,
)

RESUME = "apps.mail.services.campaign.dispatch.resume"


def run_now(target, *args, **_options):
    target(*args)


class ResumePausedFailureTests(TestCase):
    def setUp(self):
        self.campaign = EmailCampaign.objects.create(subject="Hi", body="<p>Hello</p>", audience_type="manual")
        RecipientLog.objects.create(campaign=self.campaign, email_address="sent@example.com", status="sent")
        self.paused = RecipientLog.objects.create(
            campaign=self.campaign, email_address="paused@example.com", status="paused", attempts=1
        )
        aggregate_email_campaign(self.campaign.pk)

    @override_settings(BACKGROUND_JOBS_ENABLED=True)
    def test_a_queued_campaign_is_not_resumed_twice(self):
        EmailCampaign.objects.filter(pk=self.campaign.pk).update(status="queued")
        self.assertEqual(resume_paused_email_recipients(self.campaign), 0)
        self.assertFalse(BackgroundJob.objects.exists())
        self.paused.refresh_from_db()
        self.assertEqual(self.paused.status, "paused")

    @override_settings(BACKGROUND_JOBS_ENABLED=False)
    def test_a_runner_that_cannot_start_is_reported_and_recounts_the_campaign(self):
        with (
            patch(f"{RESUME}.start_in_process_task", side_effect=RuntimeError("no threads")),
            patch(f"{RESUME}.aggregate_campaign") as aggregate,
            self.assertRaisesMessage(RuntimeError, "no threads"),
        ):
            resume_paused_email_recipients(self.campaign)

        aggregate.assert_called_once()
        self.assertEqual(aggregate.call_args.args[1], self.campaign.pk)

    @override_settings(BACKGROUND_JOBS_ENABLED=False)
    def test_a_crashing_email_runner_is_logged(self):
        with (
            patch(f"{RESUME}.start_in_process_task", side_effect=run_now),
            patch(
                "apps.mail.services.campaign.send.runner.send_to_recipients", side_effect=RuntimeError("worker died")
            ) as send,
            self.assertLogs("apps.mail.services.campaign.dispatch", "ERROR") as logs,
            self.assertRaisesMessage(RuntimeError, "worker died"),
        ):
            resume_paused_email_recipients(self.campaign)

        recipients, logs_sent = zip(*send.call_args.args[1], strict=True)
        self.assertEqual([row["email"] for row in recipients], ["paused@example.com"])
        self.assertEqual([log.pk for log in logs_sent], [self.paused.pk])
        self.assertIn(f"email campaign {self.campaign.pk} failed", logs.output[0])

    @override_settings(BACKGROUND_JOBS_ENABLED=False)
    def test_a_crashing_sms_runner_is_logged(self):
        campaign = SmsCampaign.objects.create(name="Texts", message="Hi", audience_type="manual")
        paused = SmsRecipientLog.objects.create(campaign=campaign, phone_number="+12095550123", status="paused")
        with (
            patch(f"{RESUME}.start_in_process_task", side_effect=run_now),
            patch(
                "apps.mail.services.sms.delivery.sender.send_sms_to_recipients", side_effect=RuntimeError("sns down")
            ) as send,
            self.assertLogs("apps.mail.services.campaign.dispatch", "ERROR") as logs,
            self.assertRaisesMessage(RuntimeError, "sns down"),
        ):
            resume_paused_sms_recipients(campaign)

        ((recipient, log),) = send.call_args.args[1]
        self.assertEqual((recipient["phone"], log.pk), ("+12095550123", paused.pk))
        self.assertIn(f"SMS campaign {campaign.pk} failed", logs.output[0])
