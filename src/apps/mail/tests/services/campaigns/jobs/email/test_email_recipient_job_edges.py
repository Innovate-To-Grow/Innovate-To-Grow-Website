"""The email worker's edges: a log settled before the job runs, a lost claim, no provider, an unknown failure."""

from unittest.mock import Mock, patch

from django.test import override_settings

from apps.core.models import BackgroundJob
from apps.core.services.background_jobs import claim_jobs, process_claimed_job
from apps.mail.models import RecipientLog
from apps.mail.services.campaign.send import SesSendResult

from ..durable_queue_helpers import DurableCampaignQueueTestCase

JOB = "apps.mail.services.campaign.dispatch.email_job"


@override_settings(BACKGROUND_JOBS_ENABLED=True)
class EmailRecipientJobEdgeTests(DurableCampaignQueueTestCase):
    def setUp(self):
        super().setUp()
        for target, value in (("_unsubscribe_url_for", ""), ("_recipient_context", {})):
            patcher = patch(f"{JOB}.{target}", return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        load = patch(f"{JOB}.EmailServiceConfig.load")
        load.start().return_value = Mock(source_address="Sender <sender@example.com>", ses_configuration_set_name="")
        self.addCleanup(load.stop)
        self.get_client = self.patch(f"{JOB}._get_ses_client", return_value=Mock())
        self.send = self.patch(f"{JOB}._send_via_ses")

    def patch(self, target, **kwargs):
        patcher = patch(target, **kwargs)
        mock = patcher.start()
        self.addCleanup(patcher.stop)
        return mock

    def run_job(self):
        campaign, log = self._queued_email()
        return campaign, log, claim_jobs()[0]

    def refreshed(self, *objects):
        for obj in objects:
            obj.refresh_from_db()

    def test_a_log_already_sent_completes_the_job_without_a_second_send(self):
        campaign, log, job = self.run_job()
        RecipientLog.objects.filter(pk=log.pk).update(status="sent", provider_message_id="earlier")

        self.assertTrue(process_claimed_job(job))

        self.refreshed(job, log, campaign)
        self.send.assert_not_called()
        self.assertEqual(job.status, BackgroundJob.Status.SUCCEEDED)
        self.assertEqual((log.status, log.provider_message_id), ("sent", "earlier"))
        self.assertEqual((campaign.status, campaign.sent_count), ("sent", 1))

    def test_a_log_no_longer_eligible_fails_the_job_without_sending(self):
        _campaign, log, job = self.run_job()
        RecipientLog.objects.filter(pk=log.pk).update(status="failed", error_message="Cancelled by staff.")

        self.assertFalse(process_claimed_job(job))

        self.refreshed(job, log)
        self.send.assert_not_called()
        self.assertEqual(job.status, BackgroundJob.Status.FAILED)
        self.assertIn("no longer eligible", job.last_error)
        # The failed job's mirror keeps the log failed (it replaces the reason with its own generic one).
        self.assertEqual(log.status, "failed")
        self.assertEqual(log.provider_message_id, "")

    def test_without_a_configured_provider_the_recipient_fails_before_any_call(self):
        self.get_client.return_value = None
        _campaign, log, job = self.run_job()

        self.assertFalse(process_claimed_job(job))

        self.refreshed(job, log)
        self.send.assert_not_called()
        self.assertEqual(job.status, BackgroundJob.Status.FAILED)
        self.assertIsNone(job.provider_call_started_at)
        self.assertEqual(log.status, "failed")

    def test_a_claim_lost_before_the_provider_call_never_reaches_the_provider(self):
        reached_provider = []

        def steal_claim_then_enter(*, before_provider_call, **_kwargs):
            BackgroundJob.objects.filter(kind="mail.email_recipient").update(
                claim_token=BackgroundJob.new_claim_token()
            )
            before_provider_call()
            reached_provider.append(True)
            return SesSendResult(message_id="must-not-send")

        self.send.side_effect = steal_claim_then_enter
        _campaign, log, job = self.run_job()

        self.assertFalse(process_claimed_job(job))

        self.refreshed(job, log)
        self.assertEqual(reached_provider, [])
        self.assertIsNone(job.provider_call_started_at)
        self.assertEqual(log.provider_message_id, "")
        self.assertNotIn(log.status, ("sent", "uncertain"))

    def test_an_unexpected_error_after_the_provider_call_began_is_uncertain(self):
        def enter_then_crash(*, before_provider_call, **_kwargs):
            before_provider_call()
            raise RuntimeError("socket closed mid-response")

        self.send.side_effect = enter_then_crash
        campaign, log, job = self.run_job()

        self.assertFalse(process_claimed_job(job))

        self.refreshed(job, log, campaign)
        self.assertEqual(job.status, BackgroundJob.Status.UNCERTAIN)
        self.assertEqual(log.status, "uncertain")
        self.assertIsNotNone(log.uncertain_at)
        self.assertNotIn("socket closed", log.error_message)
