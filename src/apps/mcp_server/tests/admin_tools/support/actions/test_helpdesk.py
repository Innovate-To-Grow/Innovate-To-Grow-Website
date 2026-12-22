from django.db import transaction
from django.test import override_settings

from apps.core.models import BackgroundJob, InboundMessage
from apps.helpdesk.models import IngestRecord, Ticket
from apps.helpdesk.services.ingest.pipeline import jobs
from apps.helpdesk.services.tickets.numbering import create_ticket
from apps.helpdesk.tests.helpers import queue

from ..paired.browser import url
from .browser import ActionCase


@override_settings(BACKGROUND_JOBS_ENABLED=True)
class HelpdeskActions(ActionCase):
    def test_ingest_dismissal_and_retry(self):
        obj = IngestRecord.objects.get(pk=queue(status=InboundMessage.Status.FAILED).pk)

        def read():
            row = IngestRecord.objects.get(pk=obj.pk)
            jobs_started = BackgroundJob.objects.filter(kind=jobs.INGEST_JOB_KIND).exists()
            return "dismissed" in row.result, row.status, jobs_started

        self.compare("dismiss", read, obj)
        self.assertEqual(read(), (True, InboundMessage.Status.FAILED, False))
        self.compare("retry", read, obj)
        self.assertEqual(read(), (False, InboundMessage.Status.PENDING, True))

    def test_queue_state_transitions_and_merge(self):
        ticket = create_ticket(subject="First", requester_email="requester@example.com")

        def read():
            return list(
                Ticket.objects.order_by("number").values_list(
                    "status", "unread", "merged_into_id", "resolution_code", "resolution_notes"
                )
            )

        code = Ticket.ResolutionCode.values[0]
        with transaction.atomic():
            response = self.client.post(
                url(Ticket, "changelist"),
                {
                    "action": "resolve_tickets",
                    "apply": "1",
                    "_selected_action": [str(ticket.pk)],
                    "code": code,
                    "notes": "Fixed",
                    "index": "0",
                },
            )
            self.assertEqual(response.status_code, 302)
            expected = read()
            transaction.set_rollback(True)
        self.apply("helpdesk.resolve", pks=[str(ticket.pk)], resolution=code, notes="Fixed")
        self.assertEqual(read(), expected)
        self.assertEqual(read()[0][0], Ticket.Status.RESOLVED)
        for action in ("close_tickets", "reopen_tickets", "mark_unread", "mark_read", "mark_spam", "move_to_queue"):
            with self.subTest(action=action):
                before = read()
                self.compare(action, read, ticket)
                self.assertNotEqual(read(), before)
        second = create_ticket(subject="Second", requester_email=ticket.requester_email)
        self.compare("merge_tickets", read, ticket, second)
        self.assertEqual(read()[-1][2], ticket.pk)
