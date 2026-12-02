"""Manual sync mode: a queued Sync now survives later source changes; other queued work is still cancelled."""

from django.test import override_settings

from apps.core.models import BackgroundJob
from apps.event.models import RegistrationSheetSyncConfig
from apps.event.services.registration_sheet_sync.schedule.batching import schedule_registration_sync
from apps.event.services.registration_sheet_sync.schedule.state import JOB_KIND, job_should_run
from apps.event.tests.helpers import make_member, make_registration, make_ticket
from apps.event.tests.services.registration_sheet.scheduler.test_registration_sheet_scheduler import (
    _RegistrationSheetSchedulerCase,
)


@override_settings(BACKGROUND_JOBS_ENABLED=True)
class ManualModeSyncNowTest(_RegistrationSheetSchedulerCase):
    def setUp(self):
        super().setUp()
        self.ticket = make_ticket(self.event)
        RegistrationSheetSyncConfig.objects.filter(event=self.event).update(sync_mode="manual")

    def assert_sync_now_still_queued(self, job):
        job.refresh_from_db()
        config = self.config()
        self.assertEqual(job.status, BackgroundJob.Status.PENDING)
        self.assertEqual(job.last_error, "")
        self.assertEqual(config.pending_job_id, job.pk)
        self.assertEqual(config.state, "scheduled")
        self.assertTrue(job_should_run(job))

    def test_new_registration_keeps_queued_sync_now(self):
        job = schedule_registration_sync(self.event, immediate=True)
        member = make_member(email="attendee@example.com", first_name="Ada", last_name="Lovelace")
        make_registration(member, self.event, self.ticket)
        self.assert_sync_now_still_queued(job)
        self.assertEqual(BackgroundJob.objects.filter(kind=JOB_KIND).count(), 1)
        # The kept job runs the change that arrived after it was queued.
        self.assertGreater(self.config().requested_generation, self.config().completed_generation)

    def test_settings_or_question_change_keeps_queued_sync_now(self):
        job = schedule_registration_sync(self.event, immediate=True)
        available_at = job.available_at
        self.assertIsNone(schedule_registration_sync(self.event))
        self.assert_sync_now_still_queued(job)
        self.assertEqual(job.available_at, available_at)

    def test_sync_now_waiting_for_retry_is_kept(self):
        job = schedule_registration_sync(self.event, immediate=True)
        BackgroundJob.objects.filter(pk=job.pk).update(status=BackgroundJob.Status.RETRY)
        schedule_registration_sync(self.event)
        job.refresh_from_db()
        self.assertEqual(job.status, BackgroundJob.Status.RETRY)
        self.assertEqual(self.config().pending_job_id, job.pk)

    def test_queued_automatic_work_is_still_cancelled(self):
        RegistrationSheetSyncConfig.objects.filter(event=self.event).update(sync_mode="automatic")
        job = schedule_registration_sync(self.event)
        RegistrationSheetSyncConfig.objects.filter(event=self.event).update(sync_mode="manual")
        self.assertIsNone(schedule_registration_sync(self.event))
        job.refresh_from_db()
        self.assertEqual(job.status, BackgroundJob.Status.CANCELLED)
        self.assertIsNone(self.config().pending_job_id)
        self.assertEqual(self.config().state, "idle")
