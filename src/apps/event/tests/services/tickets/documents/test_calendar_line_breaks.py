"""The ticket's event.ics is valid RFC 5545 text: no bare CR in a value, and content lines folded at 75 octets."""

import datetime

from django.test import SimpleTestCase

from apps.event.services.ticket.calendar import generate_ics


def _ics(description, name="Demo Day"):
    return generate_ics(
        event_uid="abc-123",
        event_name=name,
        event_start_date=datetime.date(2026, 4, 10),
        event_end_date=datetime.date(2026, 4, 10),
        event_location="UC Merced",
        event_description=description,
    )


def _unfold(ics):
    return ics.replace("\r\n ", "")


class CalendarLineBreaksTest(SimpleTestCase):
    def test_admin_textarea_line_breaks_become_escaped_newlines(self):
        ics = _ics("Join us\r\nfor demos\rand awards\nat noon")

        self.assertIn("DESCRIPTION:Join us\\nfor demos\\nand awards\\nat noon", ics)
        self.assertNotIn("\r", ics.replace("\r\n", ""))  # CR only as part of a CRLF line delimiter.

    def test_long_lines_are_folded_at_75_octets_without_splitting_characters(self):
        description = "Showcase of student projects — café talks, demos and awards; " * 4
        ics = _ics(description, name="Innovate to Grow — Spring Showcase " * 3)

        for line in ics.split("\r\n"):
            self.assertLessEqual(len(line.encode("utf-8")), 75, line)
        unfolded = _unfold(ics)
        self.assertIn("DESCRIPTION:" + description.replace(",", "\\,").replace(";", "\\;"), unfolded)
        self.assertIn("SUMMARY:" + "Innovate to Grow — Spring Showcase " * 3, unfolded)
