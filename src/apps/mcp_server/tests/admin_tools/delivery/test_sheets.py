from datetime import date, timedelta

from django.contrib.admin.models import LogEntry
from django.utils import timezone

from apps.core.models import BackgroundJob
from apps.event.models import Event, RegistrationSheetSyncConfig
from apps.mcp_server.tests.helpers import decide

from .support import DeliveryCase


class SheetTests(DeliveryCase):
    def setUp(self):
        super().setUp()
        self.event = Event.objects.create(name="I2G", date=date(2026, 5, 1))
        # Connect without triggering the normal post-save sync so each test starts without a queued job.
        Event.objects.filter(pk=self.event.pk).update(registration_sheet_id="private-sheet-001")
        self.target = {"event_id": str(self.event.pk)}

    def status(self):
        return self.ok("get_registration_sheet_status", self.target)

    def test_status_reads_local_state_then_sync_queues_one_job(self):
        status = self.status()
        self.assertNotIn("private-sheet", str(status))
        self.assertFalse(RegistrationSheetSyncConfig.objects.exists())
        self.assertFalse(BackgroundJob.objects.exists())
        args = status["sync_arguments"]
        queued = self.assert_queued("sync_registration_sheet", args)
        self.assertEqual(queued["requested_generation"], 1)
        self.assertEqual(self.preview["event"], "I2G")
        self.assertNotIn("private-sheet", str(self.preview))
        config = RegistrationSheetSyncConfig.objects.get(event=self.event)
        self.assertEqual(config.pending_job.payload, {**self.target, "immediate": True})
        self.assertEqual(config.pending_job, BackgroundJob.objects.get())
        self.assertEqual(self.status()["state"], "scheduled")
        self.assertTrue(LogEntry.objects.filter(object_id=str(self.event.pk), user=self.admin).exists())

    def test_a_manual_sync_uses_the_existing_scheduler(self):
        config = RegistrationSheetSyncConfig.objects.create(event=self.event, sync_mode="manual")
        self.assert_queued("sync_registration_sheet", self.status()["sync_arguments"])
        self.assert_queued("sync_registration_sheet", self.status()["sync_arguments"])
        config.refresh_from_db()
        self.assertEqual(config.requested_generation, 2)
        self.assertEqual(BackgroundJob.objects.count(), 1)

    def test_new_registrations_between_status_and_approved_call_do_not_block_the_sync(self):
        config = RegistrationSheetSyncConfig.objects.create(event=self.event)
        args = self.status()["sync_arguments"]
        decide(self.ok("sync_registration_sheet", args), self.admin)
        # A registration save bumps the generation and reschedules; the destination and mapping are unchanged.
        RegistrationSheetSyncConfig.objects.filter(pk=config.pk).update(
            requested_generation=config.requested_generation + 3, state="scheduled"
        )
        result = self.ok("sync_registration_sheet", args)
        self.assertEqual(result["status"], "queued")

    def test_changed_destination_or_columns_stops_sync(self):
        args = self.status()["sync_arguments"]
        Event.objects.filter(pk=self.event.pk).update(registration_sheet_id="different")
        self.assertIn("changed", self.fails("sync_registration_sheet", args))
        args = self.status()["sync_arguments"]
        decide(self.ok("sync_registration_sheet", args), self.admin)
        RegistrationSheetSyncConfig.objects.create(event=self.event, header_row=2)
        self.assertIn("changed", self.fails("sync_registration_sheet", args))
        self.assertFalse(BackgroundJob.objects.exists())

    def test_disconnected_and_running_states_are_not_overridden(self):
        args = self.status()["sync_arguments"]
        RegistrationSheetSyncConfig.objects.create(event=self.event, state="running", last_error="private detail")
        status = self.status()
        self.assertNotIn("private detail", str(status))
        self.assertIn(status["blocked"], self.fails("sync_registration_sheet", args))
        Event.objects.filter(pk=self.event.pk).update(registration_sheet_id="")
        self.assertFalse(self.status()["connected"])
        self.assertIn("Connect", self.fails("sync_registration_sheet", args))
        self.assertFalse(BackgroundJob.objects.exists())

    def test_sync_cannot_start_when_a_conflict_arises_after_review(self):
        args = self.status()["sync_arguments"]
        decide(self.ok("sync_registration_sheet", args), self.admin)
        RegistrationSheetSyncConfig.objects.create(event=self.event, state="blocked")
        self.assertIn("data changed", self.fails("sync_registration_sheet", args))
        self.assertFalse(BackgroundJob.objects.exists())

    def test_new_blocked_attempt_or_changed_conflict_count_requires_fresh_review(self):
        attempted = timezone.now()
        config = RegistrationSheetSyncConfig.objects.create(
            event=self.event, state="blocked", last_attempt_at=attempted, last_conflict_count=2
        )
        for change in ({"last_attempt_at": attempted + timedelta(minutes=1)}, {"last_conflict_count": 3}):
            with self.subTest(change=change):
                args = self.status()["sync_arguments"]
                decide(self.ok("sync_registration_sheet", args), self.admin)
                RegistrationSheetSyncConfig.objects.filter(pk=config.pk).update(**change)
                self.assertIn("data changed", self.fails("sync_registration_sheet", args))
                self.assertFalse(BackgroundJob.objects.exists())
        self.assert_queued("sync_registration_sheet", self.status()["sync_arguments"])

    def test_blocked_sync_can_be_manually_retried_with_fresh_review(self):
        config = RegistrationSheetSyncConfig.objects.create(
            event=self.event, state="blocked", last_conflict_count=2, last_error="private detail"
        )
        status = self.status()
        self.assertEqual(status["state"], "blocked")
        self.assertNotIn("private detail", str(status))
        self.assertNotIn("blocked", status)
        queued = self.assert_queued("sync_registration_sheet", status["sync_arguments"])
        self.assertEqual(self.preview["last_conflicts"], 2)
        self.assertEqual(self.preview["conflict_notice"], status["conflict_notice"])
        config.refresh_from_db()
        self.assertEqual(config.state, "scheduled")
        self.assertEqual(str(config.pending_job_id), queued["job_id"])

    def test_a_disconnected_event_says_where_to_connect_a_sheet(self):
        self.assertNotIn("connect_url", self.status())
        Event.objects.filter(pk=self.event.pk).update(registration_sheet_id="")
        status = self.status()
        self.assertIn("Registration Google Sheet > Manage sync", status["blocked"])
        self.assertIn("registration.sheet_settings", status["blocked"])
        self.assertTrue(status["connect_url"].endswith(f"/admin/event/event/{self.event.pk}/sheet-sync/"))
        self.assertNotIn("sync_arguments", status)

    def test_generic_action_cannot_bypass_the_managed_sync(self):
        model = {"model": "event.Event"}
        action = "sync_registrations_to_sheet"
        described = self.ok("describe_model", model)
        self.assertNotIn(action, {entry["name"] for entry in described["actions"]})
        reasons = {entry["name"]: entry["reason"] for entry in described["unavailable_actions"]}
        self.assertIn("use sync_registration_sheet", reasons[action])
        message = self.fails("run_admin_action", {**model, "action": action, "pks": [str(self.event.pk)]})
        self.assertIn("No admin action", message)
        self.assertIn("use sync_registration_sheet", message)
