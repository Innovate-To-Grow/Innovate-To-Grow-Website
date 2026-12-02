"""An immediate member sheet sync: no debounce delay, one coalesced job, and failures surfaced when asked."""

from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.authn.services.members.sheet_sync import scheduler
from apps.core.models import BackgroundJob

SYNC = "apps.authn.services.members.sheet_sync.sync_members_to_sheet"


class ScheduleImmediateSyncTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(setattr, scheduler, "_sync_timer", None)

    @override_settings(BACKGROUND_JOBS_ENABLED=False)
    @patch("apps.authn.services.members.sheet_sync.scheduler.threading.Timer")
    def test_without_background_jobs_a_zero_delay_timer_is_started(self, timer_class):
        scheduler._sync_timer = None

        scheduler.schedule_immediate_sync()

        timer_class.assert_called_once_with(0, scheduler._run_in_process_sync)
        timer_class.return_value.start.assert_called_once()
        self.assertTrue(timer_class.return_value.daemon)
        self.assertFalse(BackgroundJob.objects.exists())

    @override_settings(BACKGROUND_JOBS_ENABLED=True)
    def test_with_background_jobs_the_job_is_due_now_and_coalesced(self):
        before = timezone.now()

        scheduler.schedule_immediate_sync()
        scheduler.schedule_immediate_sync()

        job = BackgroundJob.objects.get(kind=scheduler.MEMBER_SHEET_JOB_KIND)
        self.assertLessEqual(job.available_at, timezone.now())
        self.assertGreaterEqual(job.available_at, before)

    @override_settings(BACKGROUND_JOBS_ENABLED=True)
    def test_immediate_sync_pulls_a_debounced_job_forward(self):
        job = scheduler._enqueue_durable_sync(immediate=False)
        self.assertGreater(job.available_at, timezone.now() + timedelta(seconds=scheduler.DEBOUNCE_SECONDS - 5))

        scheduler.schedule_immediate_sync()

        job.refresh_from_db()
        self.assertLessEqual(job.available_at, timezone.now())
        self.assertEqual(BackgroundJob.objects.filter(kind=scheduler.MEMBER_SHEET_JOB_KIND).count(), 1)


class FlushPendingSyncTests(TestCase):
    def setUp(self):
        cache.clear()

    @patch(SYNC, side_effect=RuntimeError("sheets down"))
    def test_failure_is_logged_and_suppressed_by_default(self, _sync):
        with self.assertLogs(scheduler.logger, level="ERROR") as logs:
            scheduler._flush_pending_sync()

        self.assertIn("Member sheet sync failed.", logs.output[0])

    @patch(SYNC, side_effect=RuntimeError("sheets down"))
    def test_failure_is_raised_when_requested(self, _sync):
        with self.assertLogs(scheduler.logger, level="ERROR"), self.assertRaisesMessage(RuntimeError, "sheets down"):
            scheduler._flush_pending_sync(raise_errors=True)

    @patch(SYNC)
    def test_success_runs_a_debounced_sync(self, sync):
        scheduler._flush_pending_sync(raise_errors=True)

        sync.assert_called_once_with(sync_type="debounced")
