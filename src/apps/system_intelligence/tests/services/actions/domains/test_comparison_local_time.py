"""Approval cards show datetimes in the site's time zone, not in UTC wall-clock time.

A stored value is serialized as UTC ISO text; formatting it without converting showed an evening time as the next
morning, so an approver could approve a time 7-8 hours off from what they read.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase, override_settings
from django.utils import formats

from apps.cms.models import NewsArticle
from apps.system_intelligence.services.actions.comparison import field_display


def _short(naive):
    return formats.date_format(naive, "SHORT_DATETIME_FORMAT")


@override_settings(TIME_ZONE="America/Los_Angeles")
class ApprovalCardLocalTimeTests(SimpleTestCase):
    def test_a_stored_utc_value_is_shown_in_site_time(self):
        for raw in ("2026-12-06T01:00:00Z", datetime(2026, 12, 6, 1, 0, tzinfo=ZoneInfo("UTC"))):
            with self.subTest(raw=raw):
                shown = field_display.display_value(NewsArticle, "published_at", raw)
                self.assertEqual(shown, _short(datetime(2026, 12, 5, 17, 0)))

    def test_a_naive_proposed_value_is_shown_as_given(self):
        shown = field_display.display_value(NewsArticle, "published_at", "2026-12-05T09:00:00")

        self.assertEqual(shown, _short(datetime(2026, 12, 5, 9, 0)))
