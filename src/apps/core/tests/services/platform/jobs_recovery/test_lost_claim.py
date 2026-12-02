"""A worker whose claim was taken away (stale recovery requeued the job) must not overwrite the newer state with
its late success or failure, nor mirror it; and a claim batch is never empty-sized."""

from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from apps.core.models import BackgroundJob
from apps.core.services.background_jobs import claim_jobs, enqueue_job, process_claimed_job, recover_stale_jobs

Status = BackgroundJob.Status
WORKER = "apps.core.services.background_jobs.worker"


class LostClaimTests(TestCase):
    def claim_then_lose(self, key):
        enqueue_job(kind="test.echo", dedupe_key=key, payload={})
        (claimed,) = claim_jobs()
        BackgroundJob.objects.filter(pk=claimed.pk).update(claimed_at=timezone.now() - timedelta(hours=1))
        recover_stale_jobs(stale_after=timedelta(minutes=10))
        return claimed

    def test_a_late_success_does_not_complete_a_requeued_job(self):
        claimed = self.claim_then_lose("late-success")

        with (
            patch(f"{WORKER}.get_handler", return_value=lambda _job: None),
            patch(f"{WORKER}.notify_job_state") as mirror,
        ):
            self.assertTrue(process_claimed_job(claimed))

        mirror.assert_not_called()
        claimed.refresh_from_db()
        self.assertEqual((claimed.status, claimed.completed_at), (Status.RETRY, None))

    def test_a_late_failure_does_not_fail_a_requeued_job(self):
        claimed = self.claim_then_lose("late-failure")

        def boom(_job):
            raise RuntimeError("provider exploded")

        with patch(f"{WORKER}.get_handler", return_value=boom), patch(f"{WORKER}.notify_job_state") as mirror:
            self.assertFalse(process_claimed_job(claimed))

        mirror.assert_not_called()
        claimed.refresh_from_db()
        self.assertEqual(claimed.status, Status.RETRY)
        self.assertNotIn("provider exploded", claimed.last_error)

    def test_a_batch_size_below_one_still_claims_one_job(self):
        for key in ("one", "two"):
            enqueue_job(kind="test.echo", dedupe_key=key, payload={})

        self.assertEqual(len(claim_jobs(batch_size=0)), 1)
