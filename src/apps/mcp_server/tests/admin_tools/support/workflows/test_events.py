from unittest.mock import patch

from django.contrib import admin
from django.test import override_settings

from apps.event.models import CheckIn, CheckInRecord, Event, EventRegistration, Question
from apps.event.tests.helpers import make_event, make_member, make_registration, make_ticket
from apps.event.tests.helpers.schedules import make_winners_schedule
from apps.mcp_server.models import McpApproval
from apps.mcp_server.tests.admin.approvals_base import decide_url

from . import EXECUTE, WorkflowTests, args


class EventTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.event = make_event()
        self.ticket = make_ticket(self.event)
        self.reg = make_registration(make_member(), self.event, self.ticket)
        self.opt_in()

    @override_settings(BACKGROUND_JOBS_ENABLED=True)
    def test_uncertain_ticket_requires_retry_of_the_original_job(self):
        from apps.core.models import BackgroundJob
        from apps.mcp_server.tests.dedicated_tools.delivery.support import ticket_job

        job = ticket_job(self.reg, BackgroundJob.Status.UNCERTAIN)
        with patch("apps.event.services.ticket.mail.send_ticket_email") as send:
            for op, params in (
                ("tickets.send", {"pks": [str(self.reg.pk)]}),
                ("tickets.send", {"event_id": str(self.event.pk)}),
                ("tickets.save_and_send", {"pk": str(self.reg.pk), "values": {"ticket": str(self.ticket.pk)}}),
            ):
                self.assertIn("review it in I2G Admin", self.refused(op, **params))
            self.assertFalse(McpApproval.objects.exists())
            status = self.ok("get_background_job_status", {"job_id": str(job.pk)})
            self.assertEqual(status["review_operation"], "jobs.retry")
            self.assertFalse(status["safe_to_retry"])
            self.assertNotIn("retry_arguments", status)
            self.assertIn("delivery", self.fails("retry_background_job", {"job_id": str(job.pk), "revision": "none"}))
            preview, result = self.approved(EXECUTE, args("jobs.retry", pks=[str(job.pk)]))
            self.assertTrue(preview["duplicate_risk"])
            self.assertEqual(result["queued"], [str(job.pk)])
            job.refresh_from_db()
            self.assertEqual(job.status, BackgroundJob.Status.RETRY)
            send.assert_not_called()

    def test_event_without_children_copies_without_an_empty_inline_parameter(self):
        source = make_event(name="Empty event", slug="empty")
        data = self.inspect("event.copy_template", pk=str(source.pk))["create_arguments"]
        self.assertNotIn("inlines", data)
        data["values"].update(name="Other", slug="other")
        self.assertIn("pk", self.ok("create_record", data))

    def test_copy_template_is_detached_and_runs_through_add_form(self):
        Question.objects.create(event=self.event, text="Attend?")
        creation = self.inspect("event.copy_template", pk=str(self.event.pk))["create_arguments"]
        self.assertEqual(len(creation["inlines"]), 2)
        self.assertFalse(creation["values"]["registration_open"])
        creation["values"].update(name="Other", slug="other")
        result = self.ok("create_record", creation)
        copy = Event.objects.get(pk=result["pk"])
        self.assertEqual(copy.questions.get().text, "Attend?")
        self.assertEqual(copy.tickets.get().name, self.ticket.name)
        self.assertFalse(EventRegistration.objects.filter(event=copy).exists())

    def test_scan_creates_once_against_the_station_event(self):
        station = CheckIn.objects.create(name="Main", event=self.event, is_active=True)
        data = {"pk": str(station.pk), "barcode": self.reg.ticket_code}
        self.assertIn("No matching", self.refused("checkin.scan", **dict(data, barcode="unknown")))
        self.assertFalse(self.inspect("checkin.scan", **data)["duplicate"])
        self.assertFalse(CheckInRecord.objects.exists())
        saved = self.apply("checkin.scan", **data)
        self.assertEqual(saved["status"], "success")
        self.assertEqual(CheckInRecord.objects.get().scanned_by, self.admin)
        duplicate = self.apply("checkin.scan", **data)
        self.assertEqual(duplicate["status"], "duplicate")
        self.assertEqual(duplicate["station_scan_count"], 1)
        self.approved("delete_record", {"model": "event.CheckInRecord", "pk": saved["record_id"]})
        self.assertFalse(CheckInRecord.objects.exists())
        CheckIn.objects.filter(pk=station.pk).update(is_active=False)
        self.assertIn("not active", self.refused("checkin.scan", **data))

    @override_settings(ADMIN_REQUIRE_CONFIRMATION=True)
    def test_winners_live_preview_and_browser_phrase(self):
        schedule = make_winners_schedule(show_winners=False)
        pk = str(schedule.pk)
        changes = {"show_winners": True, "heading": "Our winners", "custom_html": []}
        preview = self.inspect("schedule.winners_preview", pk=pk, **changes)
        self.assertIn("payload", preview)
        self.assertTrue(preview["show_winners"])
        schedule.refresh_from_db()
        self.assertFalse(schedule.show_winners)
        call = {"schedule_id": pk, **changes}
        result = self.ok("update_winners_display", call)
        approval = McpApproval.objects.get(pk=result["approval_id"])
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(decide_url(approval)), "show winners")
        self.client.post(decide_url(approval), {"decision": "approve", "confirmation_word": "approve"})
        self.assertEqual(self.ok("update_winners_display", call)["status"], "approval_required")
        schedule.refresh_from_db()
        self.assertFalse(schedule.show_winners)
        self.client.post(decide_url(approval), {"decision": "approve", "confirmation_word": "show winners"})
        self.assertTrue(self.ok("update_winners_display", call)["changed"])
        schedule.refresh_from_db()
        self.assertTrue(schedule.show_winners)
        self.assertEqual(schedule.winners_display["heading"], "Our winners")

    @patch("apps.event.services.ticket.mail.send_ticket_email")
    def test_send_selected_and_event_use_live_guard_after_commit(self, send):
        data = {"pks": [str(self.reg.pk)]}
        self.inspect("tickets.send", **data)
        self.assertIn("either", self.refused("tickets.send", **data, event_id=str(self.event.pk)))
        with self.captureOnCommitCallbacks(execute=True):
            result = self.apply("tickets.send", **data)
            self.assertEqual(result["scheduled_after_commit"], 1)
            send.assert_not_called()
        send.assert_called_once_with(self.reg)
        with self.captureOnCommitCallbacks(execute=True):
            self.apply("tickets.send", event_id=str(self.event.pk))
        self.assertEqual(send.call_count, 2)
        self.assertIn("just sent", self.approved_fails(EXECUTE, args("tickets.send", event_id=str(self.event.pk))))
        with patch.object(type(admin.site._registry[EventRegistration]), "_inline_batch_allowed", return_value=False):
            self.assertIn("too many", self.refused("tickets.send", **data))

    @patch("apps.event.services.ticket.mail.send_ticket_email")
    def test_save_ticket_form_and_send(self, send):
        other = make_ticket(self.event, name="New")
        pk = str(self.reg.pk)
        with self.captureOnCommitCallbacks(execute=True):
            self.apply("tickets.save_and_send", pk=pk, values={"ticket": str(other.pk)})
            send.assert_not_called()
        send.assert_called_once()
        self.reg.refresh_from_db()
        self.assertEqual(self.reg.ticket, other)
