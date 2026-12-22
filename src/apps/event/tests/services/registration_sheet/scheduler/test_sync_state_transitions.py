"""Sheet-sync run state: lost job claims, stale generations, and how worker outcomes are mirrored."""

import uuid

from django.core.cache import cache
from django.test import TestCase

from apps.core.models import BackgroundJob
from apps.core.services.background_jobs import JobClaimLost
from apps.event.models import Event, RegistrationSheetSyncConfig
from apps.event.services.registration_sheet_sync.schedule.state import (
    JOB_KIND,
    begin_sync,
    complete_sync,
    fail_sync,
    job_should_run,
    mirror_job_state,
)
from apps.event.tests.helpers import make_event

State = RegistrationSheetSyncConfig.State


class SyncStateTransitionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.event = make_event()
        Event.objects.filter(pk=self.event.pk).update(registration_sheet_id="sheet")
        self.config = RegistrationSheetSyncConfig.objects.create(
            event=self.event, requested_generation=3, completed_generation=1
        )

    def job(self, status, **fields):
        return BackgroundJob.objects.create(
            kind=JOB_KIND,
            dedupe_key=str(uuid.uuid4()),
            payload={"event_id": str(self.event.pk)},
            status=status,
            **fields,
        )

    def reload(self):
        self.config.refresh_from_db()
        return self.config

    def test_begin_refuses_a_job_whose_claim_was_lost(self):
        job = self.job(BackgroundJob.Status.PROCESSING, claim_token=uuid.uuid4())
        job.claim_token = uuid.uuid4()
        with self.assertRaises(JobClaimLost):
            begin_sync(self.event.pk, job=job)
        self.assertNotEqual(self.reload().state, State.RUNNING)

    def test_begin_with_its_own_pending_job_clears_the_queue_marker(self):
        job = self.job(BackgroundJob.Status.PROCESSING, claim_token=uuid.uuid4())
        RegistrationSheetSyncConfig.objects.filter(pk=self.config.pk).update(pending_job=job)
        result = begin_sync(self.event.pk, job=job)
        self.assertEqual(result["captured_generation"], 3)
        config = self.reload()
        self.assertIsNone(config.pending_job_id)
        self.assertEqual(config.state, State.RUNNING)

    def test_completing_an_older_generation_changes_nothing(self):
        RegistrationSheetSyncConfig.objects.filter(pk=self.config.pk).update(completed_generation=2, state=State.IDLE)
        complete_sync(self.event.pk, 1, added=9)
        config = self.reload()
        self.assertEqual((config.completed_generation, config.last_added_count, config.state), (2, 0, State.IDLE))

    def test_partial_completion_stays_scheduled_when_work_is_queued(self):
        job = self.job(BackgroundJob.Status.PENDING)
        RegistrationSheetSyncConfig.objects.filter(pk=self.config.pk).update(pending_job=job)
        complete_sync(self.event.pk, 2, added=1)
        config = self.reload()
        self.assertEqual((config.completed_generation, config.state), (2, State.SCHEDULED))
        job.refresh_from_db()
        self.assertEqual(job.status, BackgroundJob.Status.PENDING)

    def test_failing_an_already_completed_generation_is_ignored(self):
        fail_sync(self.event.pk, 1, "late failure", blocked=True)
        config = self.reload()
        self.assertEqual(config.last_error, "")
        self.assertNotEqual(config.state, State.BLOCKED)

    def test_mirror_ignores_a_job_that_is_not_the_pending_one(self):
        pending = self.job(BackgroundJob.Status.PENDING)
        RegistrationSheetSyncConfig.objects.filter(pk=self.config.pk).update(pending_job=pending, state=State.SCHEDULED)
        mirror_job_state(self.job(BackgroundJob.Status.FAILED, last_error="other job"))
        config = self.reload()
        self.assertEqual((config.pending_job_id, config.state, config.last_error), (pending.pk, State.SCHEDULED, ""))

    def test_mirror_keeps_blocked_state_when_the_job_fails(self):
        RegistrationSheetSyncConfig.objects.filter(pk=self.config.pk).update(state=State.BLOCKED)
        mirror_job_state(self.job(BackgroundJob.Status.UNCERTAIN, last_error="maybe sent"))
        config = self.reload()
        self.assertEqual((config.state, config.last_error), (State.BLOCKED, "maybe sent"))

    def test_mirror_does_not_reschedule_a_blocked_sync_and_ignores_other_statuses(self):
        RegistrationSheetSyncConfig.objects.filter(pk=self.config.pk).update(state=State.BLOCKED)
        for status in (BackgroundJob.Status.RETRY, BackgroundJob.Status.SUCCEEDED):
            with self.subTest(status=status):
                mirror_job_state(self.job(status, last_error="ignored"))
                config = self.reload()
                self.assertEqual((config.state, config.pending_job_id, config.last_error), (State.BLOCKED, None, ""))

    def test_mirror_without_config_or_outstanding_work_does_nothing(self):
        RegistrationSheetSyncConfig.objects.filter(pk=self.config.pk).update(completed_generation=3)
        mirror_job_state(self.job(BackgroundJob.Status.FAILED, last_error="x"))
        self.assertEqual(self.reload().last_error, "")
        self.config.delete()
        mirror_job_state(self.job(BackgroundJob.Status.FAILED))
        self.assertFalse(RegistrationSheetSyncConfig.objects.exists())

    def test_job_should_run_without_a_config_when_linked(self):
        self.config.delete()
        self.assertTrue(job_should_run(self.job(BackgroundJob.Status.PENDING)))
        Event.objects.filter(pk=self.event.pk).update(registration_sheet_id="")
        self.assertFalse(job_should_run(self.job(BackgroundJob.Status.PENDING)))
