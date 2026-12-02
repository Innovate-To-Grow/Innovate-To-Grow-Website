"""Date headers past the end of the calendar (s16-01, s16-02).

'Fri, 31 Dec 9999 23:59:59 -1400' is in year 10000 in UTC. In a forwarded message it made the ticket page raise
OverflowError (shown in the site's time zone); as the message's own Date it could not be stored on SQLite and, on
PostgreSQL, was stored but could never be read back. Such a date is now dropped: the header text is shown as written.

The helpdesk's test directories are all at the repository's size limits, so this module sits beside the helpers.
"""

from datetime import UTC, datetime
from email import message_from_bytes
from email.message import EmailMessage
from email.policy import SMTP

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.core.models import InboundMessage

from ...models import Ticket, TicketMessage
from ...models.message import representable_time
from ...services.ingest.reading.parse import parse
from .. import corpus
from . import FakeReader, helpdesk_staff, ingest, queue, receive

FAR = "Fri, 31 Dec 9999 23:59:59 -1400"
HUGE_YEAR = "Fri, 31 Dec 99999999999999999999 23:59:59 +0000"


def forwarded(date: str) -> bytes:
    inner = corpus.message(subject="Original", text="inner text", message_id="<inner-far@example.org>", date=date)
    outer = EmailMessage(policy=SMTP)
    outer["From"] = "Pat Doe <pat@example.org>"
    outer["To"] = corpus.SITE
    outer["Subject"] = "Fwd: Original"
    outer["Message-ID"] = "<fwd-far@example.org>"
    outer["Date"] = "Wed, 11 Nov 2026 10:05:00 +0000"
    outer.set_content("See below.")
    outer.add_attachment(message_from_bytes(inner, policy=SMTP))
    return outer.as_bytes()


class FarDateTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client.force_login(helpdesk_staff())

    def page(self, ticket):
        return self.client.get(reverse("admin:helpdesk_ticket_change", args=[ticket.pk]))

    def test_forwarded_message_with_a_far_date_shows_the_header_text(self):
        ticket = receive(forwarded(FAR))
        [attached] = ticket.messages.get().attached_list
        self.assertIsNone(attached["sent"])
        response = self.page(ticket)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, FAR)

    def test_own_far_date_is_not_stored(self):
        reader = FakeReader()
        row = queue(corpus.message(message_id="<own-far@example.org>", date=FAR), reader=reader)
        ingest(reader)
        row.refresh_from_db()
        self.assertEqual(row.status, InboundMessage.Status.DONE, row.last_error)
        ticket = Ticket.objects.get(number=row.result["ticket"])
        message = TicketMessage.objects.get(ticket=ticket)
        self.assertIsNone(message.sent_at)
        self.assertEqual(self.page(ticket).status_code, 200)

    def test_parse_drops_dates_past_the_calendar_and_keeps_others(self):
        self.assertIsNone(parse(corpus.message(date=FAR)).sent_at)
        normal = corpus.message(date="Wed, 11 Nov 2026 10:00:00 +0000")
        huge = normal.replace(b"Wed, 11 Nov 2026 10:00:00 +0000", HUGE_YEAR.encode())  # EmailMessage refuses it
        self.assertIsNone(parse(huge).sent_at)
        sent = parse(corpus.message(date="Wed, 11 Nov 2026 10:00:00 -0800")).sent_at
        self.assertEqual(sent, datetime(2026, 11, 11, 18, 0, tzinfo=UTC))

    def test_representable_time_bounds(self):
        self.assertIsNone(representable_time(None))
        self.assertIsNone(representable_time(datetime(9999, 12, 31, 23, 0)))  # naive: read as UTC, a day from the end
        self.assertIsNone(representable_time(datetime.min.replace(tzinfo=UTC)))
        naive = datetime(2026, 1, 2, 3, 4)
        self.assertEqual(representable_time(naive), naive.replace(tzinfo=UTC))
