"""The page-view dashboard counts days and hours in the site's time zone (America/Los_Angeles), not UTC."""

from datetime import date, datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.test import TestCase, override_settings

from apps.cms.admin.analytics.page_view.stats import compute_dashboard_stats
from apps.cms.models import PageView

PACIFIC = ZoneInfo("America/Los_Angeles")


def view_at(local_time):
    view = PageView.objects.create(path="/home", ip_address="192.0.2.10")
    PageView.objects.filter(pk=view.pk).update(timestamp=local_time)


@override_settings(TIME_ZONE="America/Los_Angeles", USE_TZ=True)
class DashboardLocalDayTests(TestCase):
    def setUp(self):
        cache.clear()

    def stats_at(self, local_now):
        with patch("django.utils.timezone.now", return_value=local_now.astimezone(ZoneInfo("UTC"))):
            return compute_dashboard_stats()

    def test_evening_today_counts_the_whole_local_day(self):
        view_at(datetime(2026, 12, 1, 9, 0, tzinfo=PACIFIC))  # this morning
        view_at(datetime(2026, 11, 30, 18, 0, tzinfo=PACIFIC))  # yesterday evening

        stats = self.stats_at(datetime(2026, 12, 1, 20, 0, tzinfo=PACIFIC))  # 04:00 UTC on Dec 2

        self.assertEqual(stats["today_views"], 1)
        hourly = {entry["hour"]: entry["count"] for entry in stats["hourly_views"]}
        self.assertEqual(hourly[9], 1)
        self.assertEqual(sum(hourly.values()), 1)
        self.assertEqual(stats["last_7_days"][-1], {"date": date(2026, 12, 1), "count": 1})
        self.assertEqual(stats["last_7_days"][-2], {"date": date(2026, 11, 30), "count": 1})
        self.assertEqual(stats["last_7_days"][0]["date"], date(2026, 11, 25))

    def test_morning_today_excludes_yesterday_evening(self):
        view_at(datetime(2026, 11, 30, 17, 30, tzinfo=PACIFIC))  # after 00:00 UTC on Dec 1
        view_at(datetime(2026, 12, 1, 8, 15, tzinfo=PACIFIC))

        stats = self.stats_at(datetime(2026, 12, 1, 10, 0, tzinfo=PACIFIC))

        self.assertEqual(stats["today_views"], 1)
        hourly = {entry["hour"]: entry["count"] for entry in stats["hourly_views"]}
        self.assertEqual((hourly[8], hourly[17]), (1, 0))
        self.assertEqual([day["count"] for day in stats["last_7_days"][-2:]], [1, 1])
        self.assertEqual(stats["week_views"], 2)
