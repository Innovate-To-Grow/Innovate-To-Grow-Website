"""Exercise the live form, formset and approval boundaries through MCP."""

from unittest.mock import patch

from django.contrib import admin
from django.db import IntegrityError

from apps.cms.models import Sponsor
from apps.event.models import CheckIn, CheckInRecord, CurrentProjectSchedule
from apps.event.tests.helpers import make_event, make_member, make_registration, make_ticket
from apps.event.tests.helpers.schedules import make_winners_schedule
from apps.mcp_server.models import McpApproval
from apps.mcp_server.services.audit.snapshots import SnapshotTooLargeError
from apps.projects.admin.semester import ProjectInline
from apps.projects.models import Semester

from .. import make_project, make_semester
from . import EXECUTE, WorkflowTests, args


class PublicationTests(WorkflowTests):
    def test_automatic_sync_requires_consent_even_when_inactive(self):
        schedule = CurrentProjectSchedule.objects.create(is_active=False)
        data = {"model": "event.CurrentProjectSchedule", "pk": str(schedule.pk), "values": {"auto_sync_enabled": True}}
        self.assertIn("opt-in", self.fails("update_record", data))
        self.assertFalse(McpApproval.objects.exists())
        self.opt_in()
        preview, _ = self.approved("update_record", data)
        self.assertIn("synchronization", str(preview))
        schedule.refresh_from_db()
        self.assertTrue(schedule.auto_sync_enabled)

    def test_schedule_and_agenda_added_in_one_approved_call(self):
        self.opt_in()
        agenda = {
            "values": {"section_type": "expo", "title": "Doors", "time_label": "10 am", "display_order": 0},
        }
        result = self.apply(
            "schedule.add",
            values={"name": "Spring", "sheet_id": "a" * 44, "tracks_gid": 0, "projects_gid": 1, "is_active": True},
            inlines={"event.EventAgendaItem": [agenda]},
        )
        schedule = CurrentProjectSchedule.objects.get(pk=result["pk"])
        self.assertEqual(schedule.agenda_items.get().title, "Doors")
        self.assertEqual(schedule.tracks_gid, 0)
        self.assertTrue(schedule.is_active)

    def test_visible_sponsor_requires_review_even_on_initial_add(self):
        data = {"model": "cms.Sponsor", "values": {"name": "Supporter"}}
        self.grant("write")
        self.assertIn("public site", self.fails("create_record", data))
        self.assertFalse(Sponsor.objects.exists())
        self.grant("full")
        self.approved("create_record", data)
        self.assertEqual(Sponsor.objects.get().name, "Supporter")

    def test_winners_custom_html_uses_display_form_and_preserves_html(self):
        schedule = make_winners_schedule()
        block = {"position": "end_of_section", "enabled": True, "html": "<p>Thank you</p>"}
        call = {"schedule_id": str(schedule.pk), "custom_html": [block]}
        schedule.show_winners = True
        schedule.save(update_fields=["show_winners"])
        self.approved("update_winners_display", call)
        schedule.refresh_from_db()
        self.assertEqual(schedule.winners_display["custom_html"][0]["html"], block["html"])

    def test_scan_integrity_error_rolls_back(self):
        event = make_event()
        station = CheckIn.objects.create(name="Door", event=event, is_active=True)
        reg = make_registration(make_member(), event, make_ticket(event))
        data = args("checkin.scan", pk=str(station.pk), barcode=reg.ticket_code)
        with patch("apps.mcp_server.services.operations.adapters.events.record_scan", side_effect=IntegrityError):
            self.assertIn("Could not finalize", self.approved_fails(EXECUTE, data))
        self.assertFalse(CheckInRecord.objects.exists())


class FormsetTests(WorkflowTests):
    def test_readonly_log_inlines_have_no_write_permissions(self):
        for label in ("mail.SmsCampaign", "cms.NewsFeedSource"):
            item = self.ok("describe_model", {"model": label})["inlines"][0]
            self.assertFalse(any(item["permissions"].values()))
            self.assertEqual(item["form_fields"], [])

    def test_inline_limits_apply_to_existing_and_new_rows_together(self):
        semester = make_semester()
        make_project(semester)
        patch_set = {"projects.Project": [{"values": {"project_title": "New"}}]}
        data = {"model": "projects.Semester", "pk": str(semester.pk), "values": {}, "inlines": patch_set}
        with patch.object(ProjectInline, "max_num", 1):
            self.assertIn("Too many rows", self.fails("update_record", data))
        with patch.object(ProjectInline, "max_num", 1), patch("django.forms.formsets.DEFAULT_MAX_NUM", 0):
            self.assertIn("Too many inline", self.fails("update_record", data))
        self.assertFalse(McpApproval.objects.exists())

    def test_duplicate_fk_alias_is_rejected(self):
        semester = make_semester()
        data = {
            "model": "projects.Project",
            "values": {"project_title": "A", "semester_id": str(semester.pk), "semester": str(semester.pk)},
        }
        self.assertIn("more than once", self.fails("create_record", data))

    def test_protected_or_oversize_bulk_delete_never_creates_an_approval(self):
        semester = make_semester()
        data = {"model": "projects.Semester", "pks": [str(semester.pk)], "action": "delete_selected"}
        ma = admin.site._registry[Semester]
        with patch.object(ma, "get_deleted_objects", return_value=([], {}, {"other"}, [])):
            self.assertIn("blocks this deletion", self.fails("run_admin_action", data))
        with patch("apps.mcp_server.services.audit.snapshots.rows_for_delete", side_effect=SnapshotTooLargeError):
            self.assertIn("smaller batches", self.fails("run_admin_action", data))
        self.assertFalse(McpApproval.objects.exists())
