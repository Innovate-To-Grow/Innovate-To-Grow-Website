from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.contrib import admin
from django.test import override_settings
from django.utils import timezone

from apps.core.models import BackgroundJob
from apps.event.models import EventRegistration
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.services.tools.delivery.ticket_state import HELD, UNCERTAIN_NOTE

from .support import STATUS, TicketCase, ticket_job

Status = BackgroundJob.Status


class TicketStatusTests(TicketCase):
    def test_every_state_its_count_and_what_a_send_may_take(self):
        now = timezone.now()
        error = "SMTP 550 rejected ada.example@example.com, see https://mail.example.com/550"
        regs = {
            "Ada": self.register("Ada", "ada@example.com"),
            "Ben": self.register("Ben", "ben@example.com", ticket_email_sent_at=now - timedelta(days=1)),
            "Cy": self.register("Cy", "cy@example.com", ticket_email_error=error),
            "Di": self.register("Di"),  # phone-only: no address at all
            "Eve": self.register("Eve", "eve@example.com"),
            "Flo": self.register("Flo", "flo@example.com"),
            "Gus": self.register("Gus", "gus@example.com"),
            "Hal": self.register("Hal", "hal@example.com"),
            "Ida": self.register("Ida", "ida@example.com", ticket_email_sent_at=now),
            "Jo": self.register("Jo", "jo@example.com", ticket_email_sent_at=now - timedelta(days=1)),
        }
        ticket_job(regs["Eve"], Status.RETRY)
        ticket_job(regs["Flo"], Status.PROCESSING)
        ticket_job(regs["Gus"], Status.UNCERTAIN)
        ticket_job(regs["Hal"], Status.CANCELLED)
        ticket_job(regs["Ida"], Status.SUCCEEDED, minutes_ago=10)  # older than the send it made: sent
        ticket_job(regs["Jo"], Status.FAILED)  # a resend failed after the first send
        data = self.status(*regs.values())
        self.assertEqual(
            self.states(data),
            {
                "Ada": "not_sent",
                "Ben": "sent",
                "Cy": "failed",
                "Di": "skipped",
                "Eve": "queued",
                "Flo": "sending",
                "Gus": "uncertain",
                "Hal": "cancelled",
                "Ida": "sent",
                "Jo": "failed",
            },
        )
        rows = {row["attendee_name"].split()[0]: row for row in data["registrations"]}
        self.assertEqual((rows["Ada"]["email_addresses"], rows["Di"]["email_addresses"]), (1, 0))
        self.assertEqual(rows["Cy"]["last_error"], "SMTP 550 rejected [address], see [link]")
        self.assertEqual(rows["Eve"]["latest_job"]["status"], Status.RETRY)
        self.assertEqual(rows["Gus"]["ticket_code"], regs["Gus"].ticket_code)
        self.assertEqual(rows["Ada"]["event"], "Fall Showcase")
        counts = {"not_sent": 1, "sent": 2, "failed": 2, "skipped": 1, "queued": 1, "sending": 1, "uncertain": 1}
        self.assertEqual(data["counts"], {**counts, "cancelled": 1})
        self.assertEqual(data["note"], UNCERTAIN_NOTE)
        sendable = [str(regs[name].pk) for name in ("Ada", "Ben", "Cy", "Hal", "Ida", "Jo")]
        self.assertEqual(data["send_arguments"]["registration_ids"], sendable)
        held = {"Di": "skipped", "Eve": "queued", "Flo": "sending", "Gus": "uncertain"}
        self.assertEqual(data["left_out"], {str(regs[name].pk): HELD[state] for name, state in held.items()})
        self.assertNotIn("@", str(data))
        call = McpCallLog.objects.filter(tool=STATUS).latest("created_at")
        self.assertEqual((call.rows_read, call.reversibility), (10, McpCallLog.Reversibility.NONE))
        self.assertEqual(BackgroundJob.objects.count(), 6)

    def test_a_secondary_address_counts_and_every_sendable_registration_is_offered(self):
        both = self.register("Ada", "ada@example.com", attendee_secondary_email="ada.alt@example.com")
        secondary_only = self.register("Ben", attendee_secondary_email="ben.alt@example.com")
        data = self.status(both, secondary_only)
        self.assertEqual([row["email_addresses"] for row in data["registrations"]], [2, 1])
        self.assertEqual(self.states(data), {"Ada": "not_sent", "Ben": "not_sent"})
        self.assertNotIn("left_out", data)
        self.assertEqual(len(data["send_arguments"]["revision"]), 64)

    def test_why_nothing_may_be_sent_now(self):
        ada, ben = self.register("Ada", "ada@example.com"), self.register("Ben", "ben@example.com")
        with override_settings(BACKGROUND_JOBS_ENABLED=False):
            self.assertIn("Background jobs must be enabled", self.status(ada)["blocked"])
        self.batch_limit.return_value = None
        self.assertIn("No email channel is active", self.status(ada)["blocked"])
        self.batch_limit.return_value = 1
        data = self.status(ada, ben)
        self.assertIn("2 ticket emails are more than one request may send", data["blocked"])
        self.assertIn("limit 1", data["blocked"])
        self.assertNotIn("send_arguments", data)
        self.batch_limit.return_value = 10
        ticket_job(ada)
        data = self.status(ada, self.register("Di"))
        self.assertIn("None of these registrations can be sent", data["blocked"])
        self.assertEqual(self.states(data), {"Ada": "queued", "Di": "skipped"})

    def test_argument_errors(self):
        ada = self.register("Ada", "ada@example.com")
        for arguments, message in (
            ({}, "tool schema"),
            ({"registration_ids": []}, "a list of registration ids"),
            ({"registration_ids": str(ada.pk)}, "a list of registration ids"),
            ({"registration_ids": [str(uuid4()) for _ in range(101)]}, "at most 100"),
            ({"registration_ids": ["CAP-1"]}, "must be a UUID"),
            ({"registration_ids": [str(ada.pk), str(ada.pk).upper()]}, "once"),
            ({"registration_ids": [str(ada.pk), str(uuid4())]}, "not found or unavailable"),
        ):
            with self.subTest(arguments=arguments):
                self.assertIn(message, self.fails(STATUS, arguments))
        self.fails(STATUS, {"registration_ids": [str(ada.pk)], "revision": "x"})  # the status takes no revision

    def test_read_access_and_the_admins_view_rights(self):
        ada = self.register("Ada", "ada@example.com")
        self.grant("read")
        self.assertEqual(self.states(self.status(ada)), {"Ada": "not_sent"})
        model_admin = admin.site._registry[EventRegistration]
        arguments = {"registration_ids": [str(ada.pk)]}
        with patch.object(model_admin, "has_view_or_change_permission", return_value=False):
            self.assertIn("does not allow you to view", self.fails(STATUS, arguments))
        with patch.object(model_admin, "get_queryset", return_value=EventRegistration.objects.none()):
            self.assertIn("not found or unavailable", self.fails(STATUS, arguments))
