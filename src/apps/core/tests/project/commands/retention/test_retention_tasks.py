"""The expired token flush and the finished background job purge as the worker runs them."""

from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from apps.authn.tests.helpers import create_test_member
from apps.core.management.commands import run_background_worker
from apps.core.management.operations import retention_maintenance
from apps.core.models import BackgroundJob
from apps.core.tests.project.commands.worker.test_run_background_worker import LOGGER_NAME, NO_JOBS_PURGED

Status = BackgroundJob.Status
FLUSH, PURGE = "Expired token flush", "Finished background job purge"
PURGED_KIND = "mail.email_recipient"
DAY = timedelta(days=1)


def retention_tasks():
    tasks = [task for task in run_background_worker.MAINTENANCE_TASKS if task[0] in (FLUSH, PURGE)]
    assert [name for name, _task in tasks] == [FLUSH, PURGE]
    return tasks


def should_stop():
    return False


class RetentionTaskLogTests(SimpleTestCase):
    def test_the_token_flush_logs_its_count_only_when_it_flushed_something(self):
        with (
            patch.object(retention_maintenance, "flush_expired_tokens", return_value=3) as flush,
            self.assertLogs(LOGGER_NAME, level="INFO") as logs,
        ):
            retention_maintenance.flush_token_tables(should_stop)

        flush.assert_called_once_with(should_stop=should_stop)
        self.assertEqual(logs.output, [f"INFO:{LOGGER_NAME}:Flushed 3 expired JWT refresh tokens"])
        with (
            patch.object(retention_maintenance, "flush_expired_tokens", return_value=0),
            self.assertNoLogs(LOGGER_NAME, level="INFO"),
        ):
            retention_maintenance.flush_token_tables()

    def test_the_job_purge_names_the_kinds_it_purged_and_logs_nothing_when_idle(self):
        purged = {**NO_JOBS_PURGED, "mail.ticket_sms": 2, "event.ticket_email": 1}
        with (
            patch.object(retention_maintenance, "purge_finished_jobs_of_kinds", return_value=purged) as purge,
            self.assertLogs(LOGGER_NAME, level="INFO") as logs,
        ):
            retention_maintenance.purge_finished_background_jobs(should_stop)

        purge.assert_called_once_with(retention_maintenance.PURGED_JOB_KINDS, should_stop=should_stop)
        self.assertEqual(
            logs.output,
            [f"INFO:{LOGGER_NAME}:Purged 3 finished background jobs (event.ticket_email: 1, mail.ticket_sms: 2)"],
        )
        with (
            patch.object(retention_maintenance, "purge_finished_jobs_of_kinds", return_value=NO_JOBS_PURGED),
            self.assertNoLogs(LOGGER_NAME, level="INFO"),
        ):
            retention_maintenance.purge_finished_background_jobs()

    def test_a_failing_flush_is_logged_and_the_job_purge_still_runs(self):
        flush = patch.object(retention_maintenance, "flush_expired_tokens", side_effect=RuntimeError("database down"))
        purge = patch.object(
            retention_maintenance, "purge_finished_jobs_of_kinds", return_value={**NO_JOBS_PURGED, "mail.ticket_sms": 1}
        )
        with flush, purge as purge_mock, self.assertLogs(LOGGER_NAME, level="INFO") as logs:
            run_background_worker.run_maintenance(retention_tasks())

        purge_mock.assert_called_once()
        self.assertEqual(
            [(record.levelname, record.getMessage()) for record in logs.records],
            [("ERROR", f"{FLUSH} failed"), ("INFO", "Purged 1 finished background jobs (mail.ticket_sms: 1)")],
        )


class RetentionTaskRowsTests(TestCase):
    """The declared tasks against real rows: what the worker leaves behind after an hourly run."""

    def job(self, kind, status, finished_ago):
        completed_at = None if finished_ago is None else timezone.now() - finished_ago
        return BackgroundJob.objects.create(kind=kind, dedupe_key=uuid4().hex, status=status, completed_at=completed_at)

    def token(self, member, expires_in, *, blacklisted=False):
        token = OutstandingToken.objects.create(
            user=member, jti=uuid4().hex, token="t", expires_at=timezone.now() + expires_in
        )
        if blacklisted:
            BlacklistedToken.objects.create(token=token)
        return token

    def test_each_covered_kind_loses_its_old_finished_jobs_and_keeps_the_rest(self):
        finished = (Status.SUCCEEDED, Status.FAILED, Status.CANCELLED)
        for kind in retention_maintenance.PURGED_JOB_KINDS:
            with self.subTest(kind=kind):
                BackgroundJob.objects.all().delete()
                for status in finished:
                    self.job(kind, status, 8 * DAY)
                kept = {self.job(kind, status, 6 * DAY).pk for status in finished}
                kept |= {
                    self.job(kind, status, 30 * DAY).pk
                    for status in (Status.UNCERTAIN, Status.PENDING, Status.PROCESSING, Status.RETRY)
                }

                retention_maintenance.purge_finished_background_jobs()

                self.assertEqual(set(BackgroundJob.objects.values_list("pk", flat=True)), kept)

    def test_the_worker_flushes_expired_tokens_and_purges_old_finished_jobs_and_nothing_else(self):
        member = create_test_member("retention-owner@example.com")
        self.token(member, -DAY, blacklisted=True)
        live = {self.token(member, DAY).pk, self.token(member, 2 * DAY, blacklisted=True).pk}
        self.job(PURGED_KIND, Status.SUCCEEDED, 8 * DAY)
        self.job("mail.ticket_sms", Status.FAILED, 30 * DAY)
        kept = {
            self.job(PURGED_KIND, Status.SUCCEEDED, 6 * DAY).pk,  # finished too recently
            self.job(PURGED_KIND, Status.UNCERTAIN, 30 * DAY).pk,  # waits for an Admin
            self.job(PURGED_KIND, Status.RETRY, None).pk,  # still to be sent
            self.job("cms.amplify_redirects", Status.SUCCEEDED, 30 * DAY).pk,  # the ledger the next sync reads
            self.job("mail.inbox_poll", Status.SUCCEEDED, 30 * DAY).pk,  # a kind with a purge of its own, not this one
        }

        with self.assertLogs(LOGGER_NAME, level="INFO") as logs:
            run_background_worker.run_maintenance(retention_tasks())

        self.assertEqual(set(OutstandingToken.objects.values_list("pk", flat=True)), live)
        self.assertEqual(set(BackgroundJob.objects.values_list("pk", flat=True)), kept)
        self.assertEqual(
            logs.output,
            [
                f"INFO:{LOGGER_NAME}:Flushed 1 expired JWT refresh tokens",
                f"INFO:{LOGGER_NAME}:Purged 2 finished background jobs (mail.email_recipient: 1, mail.ticket_sms: 1)",
            ],
        )
