"""R2-F-14: sync_registration_sheet answers with the job it queued (``job_id``, linked to the call), the sheet status
shows the event's latest sync job, and with background jobs off both say so in the same words."""

from datetime import date
from unittest.mock import patch

from django.test import override_settings

from apps.core.models import BackgroundJob
from apps.event.models import Event
from apps.mcp_server.models import McpCallLog, McpJobLink
from apps.mcp_server.services.tools.delivery.common import SHEET_JOBS_OFF

from .support import DeliveryCase


class SheetJobTests(DeliveryCase):
    def setUp(self):
        super().setUp()
        self.event = Event.objects.create(name="I2G", date=date(2026, 5, 1))
        # Connect without triggering the normal post-save sync, so no job is queued yet.
        Event.objects.filter(pk=self.event.pk).update(registration_sheet_id="private-sheet-001")
        self.target = {"event_id": str(self.event.pk)}

    def status(self) -> dict:
        return self.ok("get_registration_sheet_status", self.target)

    def test_the_sync_answers_with_its_job_and_the_status_shows_it(self):
        self.assertIsNone(self.status()["latest_job"])

        result = self.assert_queued("sync_registration_sheet", self.status()["sync_arguments"])

        job = BackgroundJob.objects.get()
        call = McpCallLog.objects.filter(tool="sync_registration_sheet").latest("created_at")
        self.assertEqual(result["job_id"], str(job.pk))
        self.assertIn("get_background_job_status (job_id)", result["next_step"])
        self.assertIn(f"(job {job.pk})", call.side_effects)
        link = McpJobLink.objects.get()
        self.assertEqual((link.job_id, link.call_id, link.action), (job.pk, call.pk, McpJobLink.Action.QUEUED))
        latest = self.status()["latest_job"]
        self.assertEqual((latest["job_id"], latest["status"]), (str(job.pk), job.status))
        followed = self.ok("get_background_job_status", {"job_id": result["job_id"]})
        self.assertEqual(followed["queued_by_your_mcp_call"], str(call.pk))

    def test_the_latest_job_is_this_events(self):
        other = Event.objects.create(name="Other", date=date(2026, 6, 1))
        Event.objects.filter(pk=other.pk).update(registration_sheet_id="private-sheet-002")
        self.assert_queued(
            "sync_registration_sheet",
            self.ok("get_registration_sheet_status", {"event_id": str(other.pk)})["sync_arguments"],
        )

        self.assertIsNone(self.status()["latest_job"])

    def test_a_sync_the_scheduler_queued_no_job_for_has_no_job_id(self):
        with patch("apps.mcp_server.services.tools.delivery.sheets.schedule_registration_sync", return_value=None):
            result = self.assert_queued("sync_registration_sheet", self.status()["sync_arguments"])

        self.assertIsNone(result["job_id"])
        self.assertFalse(McpJobLink.objects.exists())

    @override_settings(BACKGROUND_JOBS_ENABLED=False)
    def test_with_jobs_off_the_status_and_the_sync_say_why(self):
        status = self.status()

        self.assertEqual(status["blocked"], SHEET_JOBS_OFF)
        self.assertNotIn("sync_arguments", status)
        message = self.fails("sync_registration_sheet", {**self.target, "revision": "from-an-earlier-status"})
        self.assertEqual(message, SHEET_JOBS_OFF)
        self.assertFalse(BackgroundJob.objects.exists())
