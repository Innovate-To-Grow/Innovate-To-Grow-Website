"""Retrying jobs on the Background Jobs admin waits for the typed word while ``ADMIN_REQUIRE_CONFIRMATION`` is on (as in
production), like any other admin's list action. The page itself stays read-only."""

from django.contrib.admin import helpers
from django.contrib.messages import get_messages
from django.core.cache import cache
from django.test import TestCase, override_settings

from apps.core.models import BackgroundJob
from apps.core.tests.admin.jobs.test_background_job_retry_action import CHANGELIST, Status, job_in
from apps.event.tests.helpers import make_admin

CONFIRM_URL = f"{CHANGELIST}confirm-action/"
PENDING_ACTION = "_admin_pending_action_core_backgroundjob"
PENDING_CHANGE = "_admin_pending_change_core_backgroundjob"


@override_settings(ADMIN_REQUIRE_CONFIRMATION=True)
class RetryJobsConfirmationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client.force_login(make_admin(email="admin@example.com"))
        self.failed = job_in(Status.FAILED, "failed")

    def choose_retry(self, *jobs):
        return self.client.post(
            CHANGELIST,
            {
                "action": "retry_selected_jobs",
                "index": "0",
                "select_across": "0",
                helpers.ACTION_CHECKBOX_NAME: [str(job.pk) for job in jobs],
            },
        )

    def confirm(self, word):
        token = self.client.session[PENDING_ACTION]["token"]
        return self.client.post(CONFIRM_URL, {"confirmation_word": word, "token": token}, follow=True)

    def assert_status(self, job, status):
        job.refresh_from_db()
        self.assertEqual(job.status, status)

    def test_choosing_retry_holds_the_jobs_for_the_typed_word(self):
        response = self.choose_retry(self.failed)

        self.assertRedirects(response, CONFIRM_URL, fetch_redirect_response=False)
        self.assert_status(self.failed, Status.FAILED)
        page = self.client.get(CONFIRM_URL)
        self.assertContains(page, "Explicitly retry selected failed/uncertain jobs")
        self.assertContains(page, '<strong>"background job"</strong>')

    def test_without_the_word_nothing_is_retried(self):
        self.choose_retry(self.failed)

        for word in ("", "retry", "background jobs"):
            with self.subTest(word=word):
                response = self.confirm(word)

                self.assertContains(response, "Please type")
                self.assert_status(self.failed, Status.FAILED)
        self.assertIn(PENDING_ACTION, self.client.session)  # still waiting: the right word still works

    def test_the_word_retries_the_chosen_jobs_and_only_those(self):
        uncertain, done = job_in(Status.UNCERTAIN, "uncertain"), job_in(Status.SUCCEEDED, "done")
        not_chosen = job_in(Status.FAILED, "not chosen")
        self.choose_retry(self.failed, uncertain, done)

        response = self.confirm("Background Job")  # capitals do not matter, as elsewhere

        self.assertIn("Queued 2 job(s) for explicit retry.", [str(m) for m in get_messages(response.wsgi_request)])
        for job, status in (
            (self.failed, Status.RETRY),
            (uncertain, Status.RETRY),
            (done, Status.SUCCEEDED),
            (not_chosen, Status.FAILED),
        ):
            self.assert_status(job, status)
        self.assertNotIn(PENDING_ACTION, self.client.session)

    def test_the_page_stays_read_only(self):
        for suffix in ("delete/", "change/"):
            with self.subTest(page=suffix):
                response = self.client.post(f"{CHANGELIST}{self.failed.pk}/{suffix}", {"post": "yes"})

                self.assertEqual(response.status_code, 403)  # Django's own refusal, not a confirmation page
        self.assertTrue(BackgroundJob.objects.filter(pk=self.failed.pk).exists())
        self.assertNotIn(PENDING_CHANGE, self.client.session)
