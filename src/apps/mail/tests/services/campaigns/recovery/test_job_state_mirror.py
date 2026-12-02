"""Mirroring outbox state into recipient logs: what a crashed job's log proves, and when a mirror must do nothing."""

from django.test import TestCase, override_settings

from apps.core.models import BackgroundJob
from apps.event.tests.helpers import make_superuser
from apps.mail.models import EmailCampaign, RecipientLog
from apps.mail.services.campaign.dispatch import queue_email_campaign
from apps.mail.services.campaign.dispatch.job_state import resolve_stale_delivery_job, sync_delivery_job_state

Status = BackgroundJob.Status


@override_settings(BACKGROUND_JOBS_ENABLED=True)
class JobStateMirrorTests(TestCase):
    def setUp(self):
        campaign = EmailCampaign.objects.create(
            subject="Mirror", body="<p>Body</p>", audience_type="manual", manual_emails="mirror@example.com"
        )
        queue_email_campaign(campaign, sent_by=make_superuser())
        self.log = RecipientLog.objects.get(campaign=campaign)
        self.job = BackgroundJob.objects.get(kind="mail.email_recipient")

    def set_log(self, status):
        RecipientLog.objects.filter(pk=self.log.pk).update(status=status)

    def test_a_crashed_job_takes_the_outcome_its_log_proves(self):
        cases = {
            "sent": Status.SUCCEEDED,
            "delivered": Status.SUCCEEDED,
            "uncertain": Status.UNCERTAIN,
            "retry": Status.RETRY,
            "bounced": Status.FAILED,
            "failed": Status.FAILED,
            "processing": None,
            "pending": None,
        }
        for log_status, expected in cases.items():
            with self.subTest(log_status=log_status):
                self.set_log(log_status)
                self.assertEqual(resolve_stale_delivery_job(self.job), expected)

    def test_a_job_without_a_log_or_of_an_unknown_kind_proves_nothing(self):
        self.set_log("sent")
        self.assertIsNone(resolve_stale_delivery_job(BackgroundJob(kind="mail.email_recipient", payload={})))
        foreign = BackgroundJob(kind="other.kind", payload={"recipient_log_id": str(self.log.pk)})
        self.assertIsNone(resolve_stale_delivery_job(foreign))

    def mirror(self, job, *, log_status="processing"):
        self.set_log(log_status)
        sync_delivery_job_state(job)
        self.log.refresh_from_db()
        return self.log.status

    def test_a_failed_job_marks_its_log_failed(self):
        BackgroundJob.objects.filter(pk=self.job.pk).update(status=Status.FAILED)
        self.job.refresh_from_db()
        self.assertEqual(self.mirror(self.job), "failed")
        self.assertEqual(self.log.error_message, "Delivery failed before the provider confirmed acceptance.")

    def test_states_without_a_mirror_leave_the_log_alone(self):
        for status in (Status.PENDING, Status.PROCESSING):
            with self.subTest(status=status):
                BackgroundJob.objects.filter(pk=self.job.pk).update(status=status)
                self.job.refresh_from_db()
                self.assertEqual(self.mirror(self.job), "processing")

    def test_a_job_without_a_log_id_is_ignored(self):
        job = BackgroundJob(pk=self.job.pk, kind=self.job.kind, status=Status.FAILED, payload={})
        self.assertEqual(self.mirror(job), "processing")

    def test_a_stale_snapshot_of_a_deleted_or_reclaimed_job_is_ignored(self):
        BackgroundJob.objects.filter(pk=self.job.pk).update(status=Status.FAILED)
        self.job.refresh_from_db()
        stale = BackgroundJob.objects.get(pk=self.job.pk)
        BackgroundJob.objects.filter(pk=self.job.pk).update(claim_token=BackgroundJob.new_claim_token())
        self.assertEqual(self.mirror(stale), "processing")
        BackgroundJob.objects.filter(pk=self.job.pk).delete()
        self.assertEqual(self.mirror(self.job), "processing")

    def test_a_job_of_another_kind_or_with_a_vanished_log_changes_nothing(self):
        BackgroundJob.objects.filter(pk=self.job.pk).update(status=Status.FAILED, kind="other.kind")
        self.job.refresh_from_db()
        self.assertEqual(self.mirror(self.job), "processing")

        BackgroundJob.objects.filter(pk=self.job.pk).update(kind="mail.email_recipient")
        self.job.refresh_from_db()
        RecipientLog.objects.filter(pk=self.log.pk).delete()
        sync_delivery_job_state(self.job)  # nothing left to mirror into
        self.assertFalse(RecipientLog.objects.filter(pk=self.log.pk).exists())
