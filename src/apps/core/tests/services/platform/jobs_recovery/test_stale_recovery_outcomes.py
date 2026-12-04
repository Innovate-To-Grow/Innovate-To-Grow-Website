"""Stale-claim recovery: each answer a kind's stale resolver can give, the default stale window, exhausted retries,
and a job that stopped being stale before its lock was taken."""

import uuid
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from apps.core.models import BackgroundJob
from apps.core.services.background_jobs import enqueue_job, recover_stale_jobs
from apps.core.services.background_jobs import recovery as recovery_module

Status = BackgroundJob.Status
RESOLVER = "apps.core.services.background_jobs.recovery.resolve_stale_job_state"


def stale_job(key, *, age=timedelta(hours=1), **fields):
    job, _created = enqueue_job(kind="test.safe", dedupe_key=key, payload={})
    BackgroundJob.objects.filter(pk=job.pk).update(
        status=Status.PROCESSING,
        claimed_at=timezone.now() - age,
        claim_token=BackgroundJob.new_claim_token(),
        **fields,
    )
    return job


class StaleRecoveryOutcomeTests(TestCase):
    def recover(self, resolved):
        with patch(RESOLVER, return_value=resolved):
            return recover_stale_jobs(stale_after=timedelta(minutes=10))

    def test_a_resolver_that_proves_delivery_completes_the_job(self):
        job = stale_job("proved", provider_call_started_at=timezone.now())

        self.assertEqual(self.recover(Status.SUCCEEDED), {"completed": 1, "retried": 0, "failed": 0, "uncertain": 0})

        job.refresh_from_db()
        self.assertEqual((job.status, job.last_error), (Status.SUCCEEDED, ""))
        self.assertIsNotNone(job.completed_at)
        self.assertIsNone(job.claim_token)

    def test_a_resolver_that_proves_rejection_fails_the_job(self):
        job = stale_job("rejected")

        self.assertEqual(self.recover(Status.FAILED)["failed"], 1)

        job.refresh_from_db()
        self.assertEqual((job.status, job.last_error), (Status.FAILED, "Provider definitively rejected the delivery."))

    def test_a_resolver_that_cannot_tell_quarantines_the_job(self):
        job = stale_job("unclear")

        self.assertEqual(self.recover(Status.UNCERTAIN)["uncertain"], 1)

        job.refresh_from_db()
        self.assertEqual(job.status, Status.UNCERTAIN)
        self.assertIn("Review before manually retrying", job.last_error)

    def test_a_resolver_retry_requeues_until_attempts_run_out(self):
        fresh = stale_job("retry-fresh", attempts=1, max_attempts=3)
        spent = stale_job("retry-spent", attempts=3, max_attempts=3)

        self.assertEqual(self.recover(Status.RETRY), {"completed": 0, "retried": 1, "failed": 1, "uncertain": 0})

        fresh.refresh_from_db()
        spent.refresh_from_db()
        self.assertEqual(fresh.status, Status.RETRY)
        self.assertIsNone(fresh.completed_at)
        self.assertEqual(
            (spent.status, spent.last_error),
            (Status.FAILED, "Maximum attempts reached after the worker claim expired."),
        )

    def test_without_a_resolver_a_started_provider_call_is_uncertain(self):
        job = stale_job("started", provider_call_started_at=timezone.now(), can_retry_after_claim=False)

        self.assertEqual(self.recover(None)["uncertain"], 1)

        job.refresh_from_db()
        self.assertEqual(job.status, Status.UNCERTAIN)

    def test_the_default_window_comes_from_the_delivery_rate_settings(self):
        young = stale_job("young", age=timedelta(minutes=5))
        old = stale_job("old", age=timedelta(minutes=15))

        result = recover_stale_jobs()

        young.refresh_from_db()
        old.refresh_from_db()
        self.assertEqual(result["retried"], 1)
        self.assertEqual((young.status, old.status), (Status.PROCESSING, Status.RETRY))

    def test_a_job_no_longer_stale_under_the_lock_is_left_alone(self):
        job = stale_job("reclaimed", age=timedelta(minutes=1))

        self.assertIsNone(recovery_module._recover_stale_job(job_id=job.pk, cutoff=timezone.now() - timedelta(hours=1)))
        self.assertIsNone(recovery_module._recover_stale_job(job_id=uuid.uuid4(), cutoff=timezone.now()))

        job.refresh_from_db()
        self.assertEqual(job.status, Status.PROCESSING)
