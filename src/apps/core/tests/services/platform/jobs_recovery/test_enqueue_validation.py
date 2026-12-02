"""``enqueue_job`` refuses malformed jobs before writing anything; ``retry_job`` only requeues terminal jobs."""

from django.test import TestCase

from apps.core.models import BackgroundJob
from apps.core.services.background_jobs import enqueue_job, retry_job


class EnqueueValidationTests(TestCase):
    def test_a_kind_and_a_dedupe_key_are_required(self):
        for kind, key in (("", "k"), ("test.safe", ""), (None, "k")):
            with self.subTest(kind=kind, key=key), self.assertRaises(ValueError):
                enqueue_job(kind=kind, dedupe_key=key, payload={})
        self.assertFalse(BackgroundJob.objects.exists())

    def test_the_payload_must_be_a_mapping(self):
        with self.assertRaises(TypeError):
            enqueue_job(kind="test.safe", dedupe_key="list", payload=["not", "a", "mapping"])
        self.assertFalse(BackgroundJob.objects.exists())

    def test_max_attempts_is_at_least_one(self):
        job, created = enqueue_job(kind="test.safe", dedupe_key="zero", payload={}, max_attempts=0)
        self.assertTrue(created)
        self.assertEqual(job.max_attempts, 1)

    def test_a_job_that_is_not_failed_or_uncertain_is_not_retried(self):
        job, _created = enqueue_job(kind="test.safe", dedupe_key="pending", payload={})
        self.assertFalse(retry_job(job))
        job.refresh_from_db()
        self.assertEqual(job.status, BackgroundJob.Status.PENDING)
