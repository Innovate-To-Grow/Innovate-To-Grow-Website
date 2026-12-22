"""The SMS worker's edges: a log settled before the job runs, no SNS configuration, a lost claim, a local crash."""

from unittest.mock import Mock, patch

from django.test import override_settings

from apps.core.models import BackgroundJob
from apps.core.services.background_jobs import claim_jobs, process_claimed_job
from apps.mail.models import SmsRecipientLog

from ..durable_queue_helpers import DurableCampaignQueueTestCase

JOB = "apps.mail.services.campaign.dispatch.sms_job"


@override_settings(BACKGROUND_JOBS_ENABLED=True)
class SmsRecipientJobEdgeTests(DurableCampaignQueueTestCase):
    def setUp(self):
        super().setUp()
        self.aws = Mock(sns_configured=True)
        for target, kwargs in (("AWSCredentialConfig.load", {"return_value": self.aws}), ("_send_via_sms", {})):
            patcher = patch(f"{JOB}.{target}", **kwargs)
            mock = patcher.start()
            self.addCleanup(patcher.stop)
        self.send = mock
        self.campaign, self.log = self._queued_sms()
        self.job = claim_jobs()[0]

    def run_job(self):
        result = process_claimed_job(self.job)
        for obj in (self.job, self.log, self.campaign):
            obj.refresh_from_db()
        return result

    def test_a_log_no_longer_eligible_fails_the_job_without_texting(self):
        SmsRecipientLog.objects.filter(pk=self.log.pk).update(status="uncertain")

        self.assertFalse(self.run_job())

        self.send.assert_not_called()
        self.assertEqual(self.job.status, BackgroundJob.Status.FAILED)
        self.assertIn("no longer eligible", self.job.last_error)

    def test_without_sns_configured_the_recipient_fails_before_any_call(self):
        self.aws.sns_configured = False

        self.assertFalse(self.run_job())

        self.send.assert_not_called()
        self.assertEqual(self.job.status, BackgroundJob.Status.FAILED)
        self.assertIsNone(self.job.provider_call_started_at)
        self.assertEqual(self.log.status, "failed")

    def test_a_local_crash_before_the_provider_is_a_failure_not_uncertain(self):
        self.send.side_effect = ValueError("template variable missing")

        self.assertFalse(self.run_job())

        self.assertEqual(self.job.status, BackgroundJob.Status.FAILED)
        self.assertEqual(self.log.status, "failed")
        self.assertIsNone(self.log.uncertain_at)

    def test_a_claim_lost_before_the_provider_call_never_texts(self):
        texted = []

        def steal_claim_then_enter(*, before_provider_call, **_kwargs):
            BackgroundJob.objects.filter(pk=self.job.pk).update(claim_token=BackgroundJob.new_claim_token())
            before_provider_call()
            texted.append(True)
            return "must-not-send"

        self.send.side_effect = steal_claim_then_enter

        self.assertFalse(self.run_job())

        self.assertEqual(texted, [])
        self.assertIsNone(self.job.provider_call_started_at)
        self.assertEqual(self.log.sns_message_id, "")
        self.assertNotIn(self.log.status, ("sent", "uncertain"))
