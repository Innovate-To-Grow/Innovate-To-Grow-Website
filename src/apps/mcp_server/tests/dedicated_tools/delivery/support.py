"""Registrations whose ticket emails stand in each state, for the ticket email tool tests (D-3). The email channel's
batch limit is patched: the delivery-rate settings behind it have their own tests."""

from datetime import timedelta
from unittest.mock import patch

from django.utils import timezone

from apps.authn.models import Member
from apps.core.models import BackgroundJob
from apps.core.services.background_jobs import enqueue_job
from apps.event.models import EventRegistration, Ticket
from apps.event.tests.helpers import make_event
from apps.mcp_server.tests.admin_tools.delivery.support import DeliveryCase

BATCH_LIMIT = "apps.mcp_server.services.tools.delivery.ticket_state.inline_batch_limit"
STATUS = "get_ticket_email_status"
SEND = "send_ticket_emails"


def ticket_job(registration, status=BackgroundJob.Status.PENDING, *, minutes_ago=0) -> BackgroundJob:
    """The ticket email job a public registration queues, moved to ``status``."""
    payload = {"registration_id": str(registration.pk)}
    job, _created = enqueue_job(kind="event.ticket_email", dedupe_key=f"{registration.pk}:initial", payload=payload)
    queued_at = timezone.now() - timedelta(minutes=minutes_ago)
    BackgroundJob.objects.filter(pk=job.pk).update(status=status, created_at=queued_at)
    job.refresh_from_db()
    return job


class TicketCase(DeliveryCase):
    def setUp(self):
        super().setUp()
        patcher = patch(BATCH_LIMIT, return_value=10)
        self.batch_limit = patcher.start()
        self.addCleanup(patcher.stop)
        self.event = make_event("Fall Showcase")
        self.ticket = Ticket.objects.create(event=self.event, name="General admission")

    def register(self, first_name: str, email: str = "", **fields) -> EventRegistration:
        member = Member.objects.create_user(first_name=first_name, last_name="Example", is_active=True, password="x")
        return EventRegistration.objects.create(
            member=member, event=self.event, ticket=self.ticket, attendee_email=email, **fields
        )

    def status(self, *registrations) -> dict:
        return self.ok(STATUS, {"registration_ids": [str(registration.pk) for registration in registrations]})

    def states(self, data: dict) -> dict:
        """Each registration's state, by the attendee's first name."""
        return {row["attendee_name"].split()[0]: row["state"] for row in data["registrations"]}

    def send_arguments(self, *registrations) -> dict:
        return self.status(*registrations)["send_arguments"]
