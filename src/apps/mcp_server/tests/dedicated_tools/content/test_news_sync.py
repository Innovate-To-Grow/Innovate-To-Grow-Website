"""D-9: cms_sync_news_feeds runs I2G Admin's news sync now (every active feed, or one) after approval. It reads the
outside feeds only, and the call log says a rollback cannot undo it."""

from unittest.mock import patch

from apps.cms.admin.news.feed_source import NewsFeedSourceAdmin
from apps.cms.models import NewsFeedSource, NewsSyncLog
from apps.mcp_server.models import McpCallLog

from ...admin_tools.support import AdminToolTestCase

FEED_SYNC = "apps.cms.services.news.orchestrator.sync_news"
RESULT = {"created": 2, "updated": 1, "errors": [], "warnings": ["Skipped an item with no date"]}


def feed(name: str, key: str, **extra) -> NewsFeedSource:
    return NewsFeedSource.objects.create(name=name, feed_url=f"https://{key}.example.edu/rss", source_key=key, **extra)


class SyncNewsFeedsTests(AdminToolTestCase):
    access_level = "full"

    def setUp(self):
        super().setUp()
        self.news, self.lab = feed("Campus news", "campus"), feed("Lab news", "lab")
        self.old = feed("Old feed", "old", is_active=False)

    def test_every_active_feed_syncs_and_the_call_says_it_cannot_be_undone(self):
        with patch(FEED_SYNC, return_value=RESULT) as sync:
            _, data = self.approved("cms_sync_news_feeds", {})

        self.assertEqual(sorted(call.kwargs["source_key"] for call in sync.call_args_list), ["campus", "lab"])
        self.assertEqual((data["feed_count"], data["created"], data["updated"]), (2, 4, 2))
        feed = next(item for item in data["feeds"] if item["source_id"] == str(self.news.pk))
        self.assertEqual((feed["name"], feed["warnings"], feed["errors"]), ("Campus news", RESULT["warnings"], []))
        self.assertEqual(NewsSyncLog.objects.count(), 2)
        call = McpCallLog.objects.latest("created_at")
        self.assertEqual(call.reversibility, McpCallLog.Reversibility.IRREVERSIBLE)
        self.assertIn("a rollback leaves the articles", call.side_effects)

    def test_one_feed_syncs_by_id_and_its_errors_come_back(self):
        failed = {"created": 0, "updated": 0, "errors": ["The feed could not be read"], "warnings": []}
        with patch(FEED_SYNC, return_value=failed) as sync:
            _, data = self.approved("cms_sync_news_feeds", {"source_id": str(self.lab.pk)})

        self.assertEqual(sync.call_count, 1)
        self.assertEqual(data["feeds"][0]["errors"], ["The feed could not be read"])
        self.lab.refresh_from_db()
        self.assertEqual(self.lab.last_sync_errors, "Error: The feed could not be read")

    def test_refusals_sync_nothing(self):
        with patch(FEED_SYNC, return_value=RESULT) as sync:
            self.assertIn("is not active", self.fails("cms_sync_news_feeds", {"source_id": str(self.old.pk)}))
            missing = {"source_id": "00000000-0000-0000-0000-000000000000"}
            self.assertIn("No news feed has that source_id", self.fails("cms_sync_news_feeds", missing))
            self.assertIn("valid source_id UUID", self.fails("cms_sync_news_feeds", {"source_id": "campus"}))
            unknown = self.fails("cms_sync_news_feeds", {"feed": "campus"})
            self.assertIn("feed", unknown)
            self.assertIn("source_id", unknown)  # the one argument it takes
            with patch.object(NewsFeedSourceAdmin, "has_change_permission", return_value=False):
                self.assertIn("does not allow you to change", self.fails("cms_sync_news_feeds"))
            NewsFeedSource.objects.update(is_active=False)
            self.assertIn("No active feed sources", self.fails("cms_sync_news_feeds"))

        sync.assert_not_called()
        self.assertFalse(NewsSyncLog.objects.exists())

    def test_edit_grant_cannot_publish(self):
        self.grant("write")

        with patch(FEED_SYNC, return_value=RESULT) as sync:
            self.fails("cms_sync_news_feeds")

        sync.assert_not_called()
