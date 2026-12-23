from unittest.mock import patch

from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.test import override_settings
from django.utils import timezone

from apps.core.models import BackgroundJob
from apps.core.services.background_jobs import PermanentJobError
from apps.event.models import EventRegistration
from apps.event.services.ticket.jobs import send_ticket_email_job
from apps.mcp_server.models import McpCallLog, McpJobLink
from apps.mcp_server.tests.helpers import McpTestClient, decide, make_connection, make_token

from .support import SEND, STATUS, TicketCase, ticket_job

Status = BackgroundJob.Status
QUEUED_NOTE = "Queued the ticket email over MCP."


class TicketSendTests(TicketCase):
    def test_queues_one_ticket_email_per_registration_once_an_admin_approves(self):
        ada = self.register("Ada", "ada@example.com")
        ben = self.register("Ben", "ben@example.com", ticket_email_sent_at=timezone.now())
        arguments = self.send_arguments(ada, ben)
        result = self.assert_queued(SEND, arguments)
        rows = self.preview["registrations"]
        self.assertEqual([row["ticket_code"] for row in rows], [ada.ticket_code, ben.ticket_code])
        self.assertEqual([(row["state"], row["email_addresses"]) for row in rows], [("not_sent", 1), ("sent", 1)])
        self.assertIn("/admin/event/eventregistration/", self.preview["review_in_admin"])
        self.assertNotIn("@", str(self.preview))
        call = McpCallLog.objects.filter(tool=SEND).latest("created_at")
        jobs = BackgroundJob.objects.filter(kind="event.ticket_email")
        self.assertEqual(
            sorted((job.dedupe_key, job.payload["registration_id"], job.can_retry_after_claim) for job in jobs),
            sorted((f"{reg.pk}:mcp:{call.pk}", str(reg.pk), False) for reg in (ada, ben)),
        )
        self.assertEqual(result["total"], 2)
        self.assertEqual({job["job_id"] for job in result["jobs"]}, {str(job.pk) for job in jobs})
        self.assertEqual(McpJobLink.objects.filter(call=call, action=McpJobLink.Action.QUEUED).count(), 2)
        logged = LogEntry.objects.filter(change_message=QUEUED_NOTE).values_list("object_id", flat=True)
        self.assertEqual(sorted(logged), sorted([str(ada.pk), str(ben.pk)]))
        self.assertNotIn("@", call.result_summary)
        self.assertEqual(self.states(self.status(ada, ben)), {"Ada": "queued", "Ben": "queued"})
        self.assertIn("already queued", self.fails(SEND, arguments))
        self.assertEqual(BackgroundJob.objects.count(), 2)

    def test_held_registrations_are_never_queued(self):
        queued, uncertain = self.register("Eve", "eve@example.com"), self.register("Gus", "gus@example.com")
        phone_only = self.register("Di")
        ticket_job(queued)
        ticket_job(uncertain, Status.UNCERTAIN)
        for registration, reason in (
            (queued, "is already queued"),
            (uncertain, "may have reached the person: review it in I2G Admin before any resend"),
            (phone_only, "it has no email address"),
        ):
            with self.subTest(reason):
                message = self.fails(SEND, {"registration_ids": [str(registration.pk)], "revision": "x"})
                self.assertIn(f"Nothing was queued. {registration.ticket_code}: ", message)
                self.assertIn(reason, message)
                self.assertIn(f"Run {STATUS} again.", message)
        self.assertEqual(BackgroundJob.objects.count(), 2)

    def test_a_change_after_the_status_or_the_approval_needs_a_fresh_status(self):
        ada = self.register("Ada", "ada@example.com")
        arguments = self.send_arguments(ada)
        EventRegistration.objects.filter(pk=ada.pk).update(attendee_secondary_email="ada.alt@example.com")
        self.assertIn("changed", self.fails(SEND, arguments))
        arguments = self.send_arguments(ada)
        decide(self.ok(SEND, arguments), self.admin)
        EventRegistration.objects.filter(pk=ada.pk).update(ticket_email_sent_at=timezone.now())
        self.assertIn("changed", self.fails(SEND, arguments))
        self.assertIn("changed", self.fails(SEND, {**arguments, "revision": 5}))
        self.assertIn("tool schema", self.fails(SEND, {"registration_ids": arguments["registration_ids"]}))
        other = McpTestClient(make_token(make_connection(self.admin, allow_delivery=True)))
        self.assertTrue(other.call(SEND, arguments)["isError"])  # a revision binds the connection it was read on
        self.assertFalse(BackgroundJob.objects.exists())

    def test_never_sent_in_process_nor_past_the_email_channels_rate(self):
        ada, ben = self.register("Ada", "ada@example.com"), self.register("Ben", "ben@example.com")
        arguments = self.send_arguments(ada, ben)
        with override_settings(BACKGROUND_JOBS_ENABLED=False):
            self.assertIn("Background jobs", self.fails(SEND, arguments))
        self.batch_limit.return_value = 1
        self.assertIn("Nothing was queued. 2 ticket emails are more than", self.fails(SEND, arguments))
        self.batch_limit.return_value = None
        self.assertIn("No email channel is active", self.fails(SEND, arguments))
        self.batch_limit.return_value = 10
        decide(self.ok(SEND, arguments), self.admin)
        with override_settings(BACKGROUND_JOBS_ENABLED=False):
            self.assertIn("Background jobs", self.fails(SEND, arguments))
        self.assertFalse(BackgroundJob.objects.exists())

    def test_recipient_sign_in_rights_are_bound_even_when_the_addresses_do_not_change(self):
        reg = self.register("A", "a@example.org", attendee_secondary_email="b@example.org")
        arguments = self.send_arguments(reg)
        decide(self.ok(SEND, arguments), self.admin)
        EventRegistration.objects.filter(pk=reg.pk).update(secondary_email_verified=True)
        self.assertIn("changed", self.fails(SEND, arguments))
        self.assertFalse(BackgroundJob.objects.exists())

    @patch("apps.event.services.ticket.mail.send_ticket_email")
    def test_worker_fails_closed_after_an_address_or_public_message_changes(self, send):
        reg = self.register("A", "a@example.org")
        self.assert_queued(SEND, self.send_arguments(reg))
        job = BackgroundJob.objects.get()
        self.assertNotIn("a@example.org", str(job.payload))
        send_ticket_email_job(job)
        send.assert_called_once()
        send.reset_mock()
        EventRegistration.objects.filter(pk=reg.pk).update(attendee_email="other@example.org")
        with self.assertRaisesMessage(PermanentJobError, "details changed"):
            send_ticket_email_job(job)
        EventRegistration.objects.filter(pk=reg.pk).update(attendee_email="a@example.org")
        self.event.name = "Another event"
        self.event.save(update_fields=["name"])
        with self.assertRaisesMessage(PermanentJobError, "details changed"):
            send_ticket_email_job(job)
        send.assert_not_called()

    def test_removing_the_admin_action_withholds_both_send_arguments_and_execution(self):
        reg = self.register("A", "a@example.org")
        arguments = self.send_arguments(reg)
        with patch.object(admin.site._registry[EventRegistration], "get_actions", return_value={}):
            self.assertIn("not available", self.status(reg)["blocked"])
            self.assertIn("not available", self.fails(SEND, arguments))
        self.assertFalse(BackgroundJob.objects.exists())

    def test_only_full_opted_in_connections_see_it_and_the_admins_rights_hold(self):
        ada = self.register("Ada", "ada@example.com")
        arguments = self.send_arguments(ada)
        for grant in ({"access_level": "write", "allow_delivery": True}, {"allow_delivery": False}):
            client = McpTestClient(make_token(make_connection(self.admin, **grant)))
            names = {tool["name"] for tool in client.post("tools/list").json()["result"]["tools"]}
            self.assertIn(STATUS, names)
            self.assertNotIn(SEND, names)
            self.assertIn("ticket and test emails", client.call(SEND, arguments)["content"][0]["text"])
        tools = {tool["name"]: tool for tool in self.mcp.post("tools/list").json()["result"]["tools"]}
        hints = tools[SEND]["annotations"]
        self.assertEqual((hints["readOnlyHint"], hints["destructiveHint"], hints["openWorldHint"]), (False, True, True))
        model_admin = admin.site._registry[EventRegistration]
        with patch.object(model_admin, "has_change_permission", return_value=False):
            self.assertIn("does not allow you to change", self.fails(SEND, arguments))
        with patch.object(model_admin, "get_queryset", return_value=EventRegistration.objects.none()):
            self.assertIn("not found or unavailable", self.fails(SEND, arguments))
        self.assertFalse(BackgroundJob.objects.exists())
