"""The public assistant's news context dates an article by the site's calendar day, as the news page does.

The stored timestamp is UTC, so an article published in a Pacific evening used to be listed with the next day's date.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.test import TestCase, override_settings

from apps.cms.models import NewsArticle
from apps.system_intelligence.services.public_assistant.chat import context


@override_settings(TIME_ZONE="America/Los_Angeles")
class NewsContextDateTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_an_evening_article_keeps_its_pacific_date(self):
        NewsArticle.objects.create(
            source_guid="evening-article",
            title="Evening announcement",
            source_url="https://example.com/news/evening",
            published_at=datetime(2026, 11, 30, 17, 30, tzinfo=ZoneInfo("America/Los_Angeles")),
        )

        result = context.build_public_context(use_cache=False)

        self.assertIn("- Evening announcement (2026-11-30)", result)
        self.assertNotIn("2026-12-01", result)
