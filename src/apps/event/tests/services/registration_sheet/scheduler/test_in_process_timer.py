"""The in-process fallback timer for registration-sheet sync (no durable worker): replace, fail, skip."""

import threading
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.test import TestCase

from apps.event.models import Event, RegistrationSheetSyncLog
from apps.event.services.registration_sheet_sync.sync import append
from apps.event.tests.helpers import make_event


class InProcessTimerTests(TestCase):
    def setUp(self):
        cache.clear()
        self.event_id = "event-under-test"
        self.addCleanup(append._sync_timers.pop, self.event_id, None)

    def test_new_timer_replaces_and_cancels_the_pending_one(self):
        previous = MagicMock()
        append._sync_timers[self.event_id] = previous
        timer = MagicMock()
        with patch.object(append.threading, "Timer", return_value=timer) as timer_cls:
            append._schedule_in_process_sync(self.event_id, -5, True)
        previous.cancel.assert_called_once_with()
        timer_cls.assert_called_once_with(0.0, append._run_in_process_sync, args=[self.event_id, True])
        self.assertTrue(timer.daemon)
        timer.start.assert_called_once_with()
        self.assertIs(append._sync_timers[self.event_id], timer)

    def test_timer_that_fails_to_start_is_forgotten_and_logged(self):
        timer = MagicMock()
        timer.start.side_effect = RuntimeError("can't start new thread")
        with (
            patch.object(append.threading, "Timer", return_value=timer),
            self.assertLogs(append.logger.name, level="ERROR") as logs,
        ):
            append._schedule_in_process_sync(self.event_id, 1, False)
        self.assertNotIn(self.event_id, append._sync_timers)
        self.assertIn("Unable to start the registration sheet sync timer", logs.output[0])

    def test_timer_construction_failure_is_logged(self):
        with (
            patch.object(append.threading, "Timer", side_effect=RuntimeError("no threads")),
            self.assertLogs(append.logger.name, level="ERROR"),
        ):
            append._schedule_in_process_sync(self.event_id, 1, False)
        self.assertNotIn(self.event_id, append._sync_timers)

    def test_pending_check_failure_is_logged_and_nothing_syncs(self):
        append._sync_timers[self.event_id] = threading.current_thread()
        with (
            patch.object(append, "job_should_run", side_effect=RuntimeError("db gone")),
            patch.object(append, "_flush_pending_sync") as flush,
            patch.object(append, "close_old_connections"),
            self.assertLogs(append.logger.name, level="ERROR") as logs,
        ):
            append._run_in_process_sync(self.event_id, True)
        flush.assert_not_called()
        self.assertIn("Unable to check pending registration sheet sync", logs.output[0])
        self.assertNotIn(self.event_id, append._sync_timers)


class FlushPendingSyncTests(TestCase):
    def setUp(self):
        cache.clear()
        self.event = make_event()
        # The real call would close the test transaction's connection.
        self.enterContext(patch.object(append, "close_old_connections"))

    def test_unlinked_event_is_skipped(self):
        with patch.object(append, "sync_registrations_to_sheet") as sync:
            self.assertIsNone(append._flush_pending_sync(str(self.event.pk)))
        sync.assert_not_called()

    def test_sync_type_follows_immediate_flag_or_job_payload(self):
        Event.objects.filter(pk=self.event.pk).update(registration_sheet_id="sheet")
        cases = (
            ({}, RegistrationSheetSyncLog.SyncType.APPEND),
            ({"immediate": True}, RegistrationSheetSyncLog.SyncType.FULL),
            ({"job": MagicMock(payload={"immediate": True})}, RegistrationSheetSyncLog.SyncType.FULL),
            ({"job": MagicMock(payload={})}, RegistrationSheetSyncLog.SyncType.APPEND),
        )
        for kwargs, expected in cases:
            with self.subTest(kwargs=kwargs), patch.object(append, "sync_registrations_to_sheet") as sync:
                append._flush_pending_sync(str(self.event.pk), **kwargs)
                self.assertEqual(sync.call_args.kwargs["sync_type"], expected)

    def test_failures_are_logged_and_only_raised_on_request(self):
        Event.objects.filter(pk=self.event.pk).update(registration_sheet_id="sheet")
        with (
            patch.object(append, "sync_registrations_to_sheet", side_effect=RuntimeError("sheets down")),
            self.assertLogs(append.logger.name, level="ERROR"),
        ):
            self.assertIsNone(append._flush_pending_sync(str(self.event.pk)))
            with self.assertRaisesMessage(RuntimeError, "sheets down"):
                append._flush_pending_sync(str(self.event.pk), raise_errors=True)
