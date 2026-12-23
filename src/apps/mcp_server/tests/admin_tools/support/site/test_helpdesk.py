from unittest.mock import patch

from django.contrib import admin
from django.test import override_settings
from django.urls import reverse
from django.utils.dateparse import parse_datetime

from apps.helpdesk.models import HelpdeskSettings, Ticket, TicketMessage
from apps.helpdesk.services.tickets.numbering import create_ticket
from apps.mcp_server.services.operations.protected import helpdesk as desk
from apps.mcp_server.tests.helpers import decide

from ..workflows import EXECUTE, WorkflowTests, args


@override_settings(BACKGROUND_JOBS_ENABLED=True)
class HelpdeskTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.opt_in()
        self.ticket = create_ticket(subject="Event", requester_email="requester@example.org", unread=True)
        self.pk = str(self.ticket.pk)
        self.client.force_login(self.admin)

    def test_note_ui_mcp_permissions_and_timeline(self):
        self.assertIn("Write", self.refused("helpdesk.note", pk=self.pk, body=" "))
        self.client.post(reverse("admin:helpdesk_ticket_note", args=[self.pk]), {"body": "First"})
        self.apply("helpdesk.note", pk=self.pk, body="Second")
        data = self.inspect("helpdesk.timeline", pk=self.pk)
        self.assertEqual([entry["text"] for entry in data["entries"] if entry["kind"] == "note"], ["First", "Second"])
        self.ticket.refresh_from_db()
        self.assertTrue(self.ticket.unread)
        self.assertEqual(TicketMessage.objects.filter(ticket=self.ticket, author=self.admin).count(), 2)

    def test_shadow_mode_and_reply_requires_approval_and_honors_first_review_time(self):
        data = {"pk": self.pk, "body": "Your ticket is ready"}
        self.assertIn("Shadow mode", self.refused("helpdesk.reply", **data))
        config = HelpdeskSettings.load()
        config.shadow_mode = False
        config.save()
        self.assertIn("plain email", self.refused("helpdesk.reply", **data, cc="bad"))
        call = args("helpdesk.reply", **data)
        approval = self.ok(EXECUTE, call)
        self.assertFalse(TicketMessage.objects.filter(ticket=self.ticket).exists())
        decide(approval, self.admin)
        with patch.object(desk.outbound, "queue_reply", wraps=desk.outbound.queue_reply) as queue:
            result = self.ok(EXECUTE, call)
            self.assertEqual(queue.call_args.kwargs["seen_at"], parse_datetime(approval["preview"]["reviewed_at"]))
            self.assertTrue(TicketMessage.objects.filter(pk=result["queued"], author=self.admin).exists())
        self.assertIn("already sent", self.approved_fails(EXECUTE, call))

    def test_resolve_close_reopen_and_changelist_actions(self):
        data = {"pks": [self.pk], "resolution": Ticket.ResolutionCode.values[0]}
        ma = admin.site._registry[Ticket]
        with patch.object(ma, "get_actions", return_value={}):
            self.assertIn("not available", self.refused("helpdesk.resolve", **data))
        self.assertIn("notes", self.refused("helpdesk.resolve", **data, notes="x" * 30000))
        self.apply("helpdesk.resolve", **data, notes="Handled")
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, Ticket.Status.RESOLVED)
        for action in ("close_tickets", "reopen_tickets", "mark_read", "mark_unread", "mark_spam", "move_to_queue"):
            self.apply("helpdesk.Ticket." + action, pks=[self.pk])
        self.ticket.refresh_from_db()
        self.assertFalse(self.ticket.is_automated_or_spam)

    def test_merge_refuses_one_and_prevents_notes_on_source(self):
        merge = "helpdesk.Ticket.merge_tickets"
        self.assertIn("at least two", self.refused(merge, pks=[self.pk]))
        other = create_ticket(subject="Other", requester_email=self.ticket.requester_email)
        self.apply(merge, pks=[self.pk, str(other.pk)])
        other.refresh_from_db()
        self.assertEqual(other.merged_into, self.ticket)
        self.assertIn("does not allow", self.refused("helpdesk.note", pk=str(other.pk), body="Note"))

    def test_intake_scan_and_guard(self):
        with patch.object(desk.controls, "active_reader", return_value=(None, "", "inactive")):
            self.assertIn("inactive", self.refused("helpdesk.intake", action="scan"))
        with (
            patch.object(desk.controls, "active_reader", return_value=(object(), "info@example.org", "")),
            patch.object(desk.controls.intake_jobs, "run_now", return_value=True) as scan,
        ):
            self.assertIn("since", self.refused("helpdesk.intake", action="rescan"))
            self.apply("helpdesk.intake", action="scan")
            scan.assert_called_once()
            self.apply("helpdesk.intake", action="lookback", lookback_hours=5)
