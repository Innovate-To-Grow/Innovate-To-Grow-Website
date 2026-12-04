"""The assistant's ``date_from``/``date_to`` (YYYY-MM-DD) include both days on DateTimeFields, in the site's time zone.

A bare date compared with a DateTimeField means midnight, so ``__lte`` on the last day used to keep only rows
stamped at exactly midnight: "page views on Nov 30" counted nothing, and a month's total missed its last day.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.test import TestCase, override_settings

from apps.cms.models import NewsArticle, PageView
from apps.system_intelligence.services.query_tools.tool_modules.domains.analytics import get_page_views
from apps.system_intelligence.services.query_tools.tool_modules.domains.cms import search_news
from apps.system_intelligence.services.tools.domains.analytics import _get_page_view_summary, _get_top_paths

PACIFIC = ZoneInfo("America/Los_Angeles")
DAY = "2026-11-30"


def _local(month, day, hour, minute=0):
    return datetime(2026, month, day, hour, minute, tzinfo=PACIFIC)


@override_settings(TIME_ZONE="America/Los_Angeles")
class DateRangeIncludesWholeDaysTests(TestCase):
    def setUp(self):
        cache.clear()
        views = {"/early": _local(11, 29, 23, 30), "/showcase": _local(11, 30, 15), "/late": _local(12, 1, 0, 30)}
        for path, stamp in views.items():
            view = PageView.objects.create(path=path)
            PageView.objects.filter(pk=view.pk).update(timestamp=stamp)  # timestamp is auto_now_add
        for guid, published in (("same-day", _local(11, 30, 9)), ("evening-before", _local(11, 29, 18))):
            NewsArticle.objects.create(
                title=f"Article {guid}",
                source="ucmerced",
                source_guid=guid,
                source_url=f"https://example.com/{guid}",
                published_at=published,
            )

    def test_page_view_tools_count_the_whole_last_day(self):
        self.assertEqual(get_page_views({"date_from": DAY, "date_to": DAY, "count_only": True}), "Page view count: 1")
        self.assertEqual(
            get_page_views({"date_from": "2026-11-01", "date_to": DAY, "count_only": True}), "Page view count: 2"
        )
        self.assertEqual(_get_page_view_summary(date_from=DAY, date_to=DAY)["total_views"], 1)
        self.assertEqual([row["path"] for row in _get_top_paths(date_from=DAY, date_to=DAY)["rows"]], ["/showcase"])

    def test_search_news_finds_an_article_published_on_the_day(self):
        result = search_news({"date_from": DAY, "date_to": DAY})

        self.assertIn("Showing 1 of 1 result(s).", result)
        self.assertIn("Article same-day", result)

    def test_a_full_timestamp_is_still_compared_as_given(self):
        result = get_page_views({"date_to": "2026-11-30T12:00:00-08:00", "count_only": True})

        self.assertEqual(result, "Page view count: 1")  # only the view on Nov 29
