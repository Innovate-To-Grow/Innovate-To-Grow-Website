"""A Date header UTC cannot hold reads as no date, not as a datetime that breaks the first time zone conversion.

``Fri, 31 Dec 9999 23:59:59 -1400`` parses, but converting it to UTC (as storing or comparing it does) raises
OverflowError, so one crafted header could break whatever read the message's date.
"""

from datetime import UTC, datetime, timedelta, timezone

from django.test import SimpleTestCase

from apps.core.services.email.inbound.classification.headers import date


class HeaderDateRangeTests(SimpleTestCase):
    def test_a_date_utc_cannot_hold_is_no_date(self):
        self.assertIsNone(date("Fri, 31 Dec 9999 23:59:59 -1400"))

    def test_dates_at_the_edge_of_the_range_still_parse(self):
        self.assertEqual(date("Fri, 31 Dec 9999 23:59:59 +0000"), datetime(9999, 12, 31, 23, 59, 59, tzinfo=UTC))
        self.assertEqual(
            date("Mon, 30 Nov 2026 10:00:00 -0800"),
            datetime(2026, 11, 30, 10, 0, tzinfo=timezone(timedelta(hours=-8))),
        )
