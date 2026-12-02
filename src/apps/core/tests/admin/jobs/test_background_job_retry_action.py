"""The Background jobs admin's explicit retry: only failed or uncertain jobs are requeued, and the admin is told."""

from django.contrib.messages import get_messages
from django.test import TestCase, override_settings

from apps.core.models import BackgroundJob
from apps.core.services.background_jobs import enqueue_job
from apps.event.tests.helpers import make_admin

Status = BackgroundJob.Status
CHANGELIST = "/admin/core/backgroundjob/"


def job_in(status, key):
    job, _created = enqueue_job(kind="test.safe", dedupe_key=key, payload={})
    BackgroundJob.objects.filter(pk=job.pk).update(status=status, last_error="earlier failure")
    return job


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
class RetrySelectedJobsTests(TestCase):
    def setUp(self):
        self.client.force_login(make_admin(email="admin@example.com"))

    def retry(self, *jobs):
        return self.client.post(
            CHANGELIST,
            {"action": "retry_selected_jobs", "_selected_action": [str(job.pk) for job in jobs]},
            follow=True,
        )

    def test_failed_and_uncertain_jobs_are_requeued_and_others_untouched(self):
        failed, uncertain = job_in(Status.FAILED, "failed"), job_in(Status.UNCERTAIN, "uncertain")
        done = job_in(Status.SUCCEEDED, "done")

        response = self.retry(failed, uncertain, done)

        self.assertIn("Queued 2 job(s) for explicit retry.", [str(m) for m in get_messages(response.wsgi_request)])
        for job, status in ((failed, Status.RETRY), (uncertain, Status.RETRY), (done, Status.SUCCEEDED)):
            job.refresh_from_db()
            self.assertEqual(job.status, status)
        self.assertEqual(failed.last_error, "")

    def test_a_selection_with_nothing_to_retry_warns(self):
        pending = job_in(Status.PENDING, "pending")

        response = self.retry(pending)

        self.assertIn(
            "No failed or uncertain jobs were selected.", [str(m) for m in get_messages(response.wsgi_request)]
        )
        pending.refresh_from_db()
        self.assertEqual(pending.status, Status.PENDING)
