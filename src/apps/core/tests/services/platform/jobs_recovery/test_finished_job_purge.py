"""``purge_finished_jobs_of_kinds``: finished jobs of the named kinds go a week after they finished; nothing else."""

from datetime import date, timedelta
from unittest.mock import patch
from uuid import uuid4

from django.db.models import CASCADE, SET_NULL
from django.test import TestCase
from django.utils import timezone

from apps.core.models import BackgroundJob
from apps.core.services.background_jobs import purge_finished_jobs_of_kinds, queue, retry_job
from apps.event.models import Event, RegistrationSheetSyncConfig

Status = BackgroundJob.Status
FINISHED = (Status.SUCCEEDED, Status.FAILED, Status.CANCELLED)
KINDS = ("test.alpha", "test.beta")
DAY = timedelta(days=1)
WEEK = 7 * DAY


class PurgeFinishedJobsTests(TestCase):
    def setUp(self):
        self.now = timezone.now()

    def job(self, kind, status, finished_ago):
        """A job of ``kind`` in ``status`` that finished ``finished_ago`` before ``self.now`` (``None``: it has not)."""
        return BackgroundJob.objects.create(
            kind=kind,
            dedupe_key=uuid4().hex,
            status=status,
            completed_at=None if finished_ago is None else self.now - finished_ago,
        )

    def survivors(self):
        return set(BackgroundJob.objects.values_list("pk", flat=True))

    def test_the_window_is_the_week_the_other_job_purges_use(self):
        self.assertEqual(queue.FINISHED_JOB_RETENTION, WEEK)

    def test_old_succeeded_failed_and_cancelled_jobs_of_the_kinds_go_and_recent_ones_stay(self):
        for kind in KINDS:
            for status in FINISHED:
                self.job(kind, status, WEEK + DAY)
        kept = {self.job(kind, status, WEEK - DAY).pk for kind in KINDS for status in FINISHED}

        self.assertEqual(purge_finished_jobs_of_kinds(KINDS), {"test.alpha": 3, "test.beta": 3})

        self.assertEqual(self.survivors(), kept)

    def test_uncertain_waiting_and_running_jobs_stay_however_old(self):
        kept = {
            self.job("test.alpha", status, 400 * DAY).pk
            for status in (Status.UNCERTAIN, Status.PENDING, Status.PROCESSING, Status.RETRY)
        }

        self.assertEqual(purge_finished_jobs_of_kinds(KINDS), {"test.alpha": 0, "test.beta": 0})

        self.assertEqual(self.survivors(), kept)

    def test_a_job_stays_until_it_finished_more_than_a_week_ago(self):
        exactly_a_week = self.job("test.alpha", Status.SUCCEEDED, WEEK)
        self.job("test.alpha", Status.SUCCEEDED, WEEK + timedelta(microseconds=1))

        self.assertEqual(purge_finished_jobs_of_kinds(["test.alpha"], now=self.now), {"test.alpha": 1})

        self.assertEqual(self.survivors(), {exactly_a_week.pk})

    def test_only_the_named_kinds_are_purged(self):
        other = self.job("test.other", Status.SUCCEEDED, 30 * DAY)
        self.job("test.alpha", Status.SUCCEEDED, 30 * DAY)

        self.assertEqual(purge_finished_jobs_of_kinds(["test.alpha"]), {"test.alpha": 1})
        self.assertEqual(purge_finished_jobs_of_kinds([]), {})

        self.assertEqual(self.survivors(), {other.pk})

    def test_jobs_go_in_batches_and_a_stop_request_ends_the_purge_after_the_batch_in_flight(self):
        for _index in range(5):
            self.job("test.alpha", Status.SUCCEEDED, 30 * DAY)
        asked = []

        def stop_after_one_batch():
            asked.append(True)
            return len(asked) > 1

        purged = purge_finished_jobs_of_kinds(["test.alpha"], batch_size=2, should_stop=stop_after_one_batch)

        self.assertEqual(purged, {"test.alpha": 2})
        self.assertEqual(BackgroundJob.objects.count(), 3)
        self.assertEqual(
            purge_finished_jobs_of_kinds(["test.alpha"], batch_size=2, should_stop=lambda: True), {"test.alpha": 0}
        )
        self.assertEqual(purge_finished_jobs_of_kinds(["test.alpha"], batch_size=2), {"test.alpha": 3})  # carries on
        self.assertFalse(BackgroundJob.objects.exists())

    def test_a_backlog_of_whole_batches_ends_cleanly(self):
        for _index in range(4):
            self.job("test.alpha", Status.SUCCEEDED, 30 * DAY)

        self.assertEqual(
            purge_finished_jobs_of_kinds(["test.alpha"], batch_size=2), {"test.alpha": 4}
        )  # then an empty look

        self.assertFalse(BackgroundJob.objects.exists())

    def test_a_batch_that_deletes_nothing_ends_the_purge_instead_of_spinning(self):
        # Every job that was listed has been retried, or is locked by another transaction, by the time it is deleted.
        for _index in range(3):
            self.job("test.alpha", Status.SUCCEEDED, 30 * DAY)
        asked = []

        def stop_after_five_looks():
            asked.append(True)
            return len(asked) > 5

        with patch.object(queue, "_delete_batch", return_value=0):
            purged = purge_finished_jobs_of_kinds(["test.alpha"], batch_size=2, should_stop=stop_after_five_looks)

        self.assertEqual(purged, {"test.alpha": 0})
        self.assertEqual(len(asked), 1)

    def test_a_batch_size_below_one_is_refused(self):
        with self.assertRaisesMessage(ValueError, "at least 1"):
            purge_finished_jobs_of_kinds(["test.alpha"], batch_size=0)

    def purge_while_an_admin_retries(self, job):
        """Purge ``test.alpha`` with ``job`` retried after the purge listed it and before it deleted anything."""
        delete_batch = queue._delete_batch

        def admin_retries_the_job(*args):
            self.assertTrue(retry_job(job))
            return delete_batch(*args)

        with patch.object(queue, "_delete_batch", side_effect=admin_retries_the_job):
            return purge_finished_jobs_of_kinds(["test.alpha"])

    def test_a_job_an_admin_retried_after_it_was_listed_is_not_deleted(self):
        failed = self.job("test.alpha", Status.FAILED, 30 * DAY)
        self.job("test.alpha", Status.SUCCEEDED, 30 * DAY)

        self.assertEqual(self.purge_while_an_admin_retries(failed), {"test.alpha": 1})

        self.assertEqual(self.survivors(), {failed.pk})
        failed.refresh_from_db()
        self.assertEqual(failed.status, Status.RETRY)

    def test_a_batch_whose_every_job_was_retried_meanwhile_deletes_nothing(self):
        failed = self.job("test.alpha", Status.FAILED, 30 * DAY)

        self.assertEqual(self.purge_while_an_admin_retries(failed), {"test.alpha": 0})

        self.assertEqual(self.survivors(), {failed.pk})

    def test_a_purged_job_is_cleared_from_the_registration_sheet_sync_that_still_pointed_at_it(self):
        job = self.job("test.alpha", Status.SUCCEEDED, 30 * DAY)
        config = RegistrationSheetSyncConfig.objects.create(
            event=Event.objects.create(name="I2G", date=date(2026, 5, 1)), pending_job=job
        )

        self.assertEqual(purge_finished_jobs_of_kinds(["test.alpha"]), {"test.alpha": 1})

        config.refresh_from_db()
        self.assertIsNone(config.pending_job_id)

    def test_every_relation_to_a_job_lets_it_be_deleted(self):
        # What ``delete()`` follows from a job: the reverse relations, the hidden ones (``related_name="+"``) included.
        relations = {
            (relation.related_model._meta.label, relation.field.name): relation.on_delete
            for relation in BackgroundJob._meta.get_fields(include_hidden=True)
            if relation.auto_created and not relation.concrete and (relation.one_to_many or relation.one_to_one)
        }

        self.assertEqual(
            relations,
            {("event.RegistrationSheetSyncConfig", "pending_job"): SET_NULL, ("mcp_server.McpJobLink", "job"): CASCADE},
            "The finished job purge deletes jobs through the ORM: a relation that PROTECTs a job would make it fail on "
            "every run. A new relation must be CASCADE or SET_NULL, and belongs in this list once you have checked "
            "what its rows are worth after the job is gone.",
        )
