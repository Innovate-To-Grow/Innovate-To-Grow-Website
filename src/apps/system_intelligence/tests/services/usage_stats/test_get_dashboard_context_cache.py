from datetime import date
from unittest.mock import patch

from django.core.cache import cache
from django.db import DatabaseError
from django.test import TestCase

from apps.system_intelligence.services.usage_stats import dashboard


class GetDashboardContextCacheTest(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_force_replaces_cached_data_and_midnight_starts_a_fresh_window(self):
        with (
            patch.object(dashboard, "compute_site_usage", side_effect=[1, 2, 3]) as compute,
            patch.object(dashboard.timezone, "localdate", return_value=date(2026, 6, 1)) as today,
        ):
            self.assertEqual(dashboard.get_dashboard_context()["usage"], 1)
            self.assertEqual(dashboard.get_dashboard_context()["usage"], 1)
            self.assertEqual(dashboard.get_dashboard_context(force=True)["usage"], 2)
            self.assertEqual(dashboard.get_dashboard_context()["usage"], 2)
            today.return_value = date(2026, 6, 2)
            self.assertEqual(dashboard.get_dashboard_context()["usage"], 3)
        self.assertEqual(compute.call_count, 3)

    def test_database_errors_do_not_cache_empty_data_or_disclose_details(self):
        with (
            patch.object(dashboard, "compute_site_usage", side_effect=DatabaseError("sensitive")),
            self.assertLogs(dashboard.logger, level="ERROR"),
        ):
            self.assertEqual(dashboard.get_dashboard_context(), {"usage": {"available": False}})
        self.assertTrue(dashboard.get_dashboard_context()["usage"]["available"])
