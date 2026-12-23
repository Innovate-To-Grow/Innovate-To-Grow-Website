from datetime import datetime
from unittest import mock
from zoneinfo import ZoneInfo

from django.contrib.admin.models import CHANGE, LogEntry
from django.utils import timezone

from apps.cms.models import NewsArticle, NewsFeedSource
from apps.mcp_server.models import McpCallLog, McpChange
from apps.mcp_server.services.tools.admin.writes import snapshot
from apps.projects.admin.semester import SemesterAdmin

from ..support import AdminToolTestCase, make_project, make_semester


class UpdateRecordTests(AdminToolTestCase):
    access_level = "write"

    def setUp(self):
        super().setUp()
        self.semester = make_semester(2025, 1)
        self.project = make_project(self.semester)

    def update(self, values, **extra):
        return {"model": "projects.Semester", "pk": str(self.semester.pk), "values": values, **extra}

    def test_partial_update_keeps_other_fields_and_snapshots_inlines(self):
        self.grant("full")
        _, data = self.approved("update_record", self.update({"is_published": True}))
        self.semester.refresh_from_db()
        self.assertEqual((self.semester.is_published, self.semester.year, self.semester.season), (True, 2025, 1))
        self.assertTrue(data["record"]["is_published"])
        entry = LogEntry.objects.get(object_id=str(self.semester.pk))
        self.assertEqual(entry.action_flag, CHANGE)
        self.assertIn("Is published", entry.get_change_message())
        change = McpChange.objects.get()
        self.assertEqual(change.operation, "update")
        self.assertEqual([row["model"] for row in change.before], ["projects.semester", "projects.project"])
        self.assertFalse(change.before[0]["fields"]["is_published"])
        self.assertTrue(change.after[0]["fields"]["is_published"])

    def test_boolean_false_unchecks(self):
        self.semester.is_published = True
        self.semester.save()
        # Unpublishing is destructive: refused at read-and-edit, run once approved at full access.
        self.assertIn("This change is destructive", self.fails("update_record", self.update({"is_published": False})))
        self.semester.refresh_from_db()
        self.assertTrue(self.semester.is_published)
        self.grant("full")
        self.approved("update_record", self.update({"is_published": False}))
        self.semester.refresh_from_db()
        self.assertFalse(self.semester.is_published)

    def test_split_datetime_widget(self):
        article = NewsArticle.objects.create(
            source_guid="g1", title="Old", source_url="https://example.com/a", published_at=timezone.now()
        )
        arguments = {"model": "cms.NewsArticle", "pk": str(article.pk)}
        self.grant("full")
        self.approved("update_record", {**arguments, "values": {"published_at": "2026-05-01T18:30:00+00:00"}})
        article.refresh_from_db()
        self.assertEqual(article.published_at, datetime(2026, 5, 1, 18, 30, tzinfo=ZoneInfo("UTC")))
        message = self.fails("update_record", {**arguments, "values": {"published_at": "next week"}})
        self.assertIn("ISO 8601", message)

    def test_expected_values_guard_against_concurrent_changes(self):
        self.grant("full")
        self.approved("update_record", self.update({"is_published": True}, expected={"year": 2025, "season": "1"}))
        message = self.fails("update_record", self.update({"year": 2027}, expected={"is_published": False}))
        self.assertIn("changed since you read it", message)
        self.assertIn("not a readable field", self.fails("update_record", self.update({"year": 1}, expected={"x": 1})))
        self.semester.refresh_from_db()
        self.assertEqual(self.semester.year, 2025)

    def test_change_permission_and_missing_record(self):
        with mock.patch.object(SemesterAdmin, "has_change_permission", return_value=False):
            self.assertIn("does not allow you to change", self.fails("update_record", self.update({"year": 1})))
        missing = {"model": "projects.Semester", "pk": str(self.project.pk), "values": {"year": 1}}
        self.assertIn("No semester with pk", self.fails("update_record", missing))

    def test_too_large_snapshot_still_writes_but_is_not_reversible(self):
        with mock.patch(
            "apps.mcp_server.services.tools.core.context.ToolContext.begin_change",
            side_effect=snapshot.SnapshotTooLargeError("big"),
        ):
            self.ok("update_record", self.update({"year": 2027}))
        call = McpCallLog.objects.get(tool="update_record")
        self.assertEqual(call.reversibility, McpCallLog.Reversibility.IRREVERSIBLE)
        self.assertIn("cannot be rolled back", call.side_effects)
        self.assertFalse(McpChange.objects.exists())

    def test_too_large_after_snapshot_is_noted(self):
        with mock.patch(
            "apps.mcp_server.services.tools.core.context.ToolContext.finish_change",
            side_effect=snapshot.SnapshotTooLargeError("big"),
        ):
            self.ok("update_record", self.update({"year": 2027}))
        self.assertIn("cannot be rolled back", McpCallLog.objects.get(tool="update_record").side_effects)


class FeedArticleNoteTests(AdminToolTestCase):
    """R2-F-09: an edit to an article that a news feed's sync rewrites says the next sync undoes it."""

    access_level = "write"

    def setUp(self):
        super().setUp()
        NewsFeedSource.objects.create(name="Campus News", feed_url="https://news.example.org/rss", source_key="campus")

    def edit(self, **fields) -> dict:
        values = {"source_guid": "g1", "title": "Old", "source_url": "https://news.example.org/a", **fields}
        article = NewsArticle.objects.create(published_at=timezone.now(), **values)
        self.grant("full")
        return self.approved(
            "update_record", {"model": "cms.NewsArticle", "pk": str(article.pk), "values": {"title": "New"}}
        )[1]

    def test_an_article_from_a_feed_says_its_next_sync_undoes_the_edit(self):
        note = self.edit(source="campus", raw_payload={"guid": "g1"})["note"]

        self.assertIn("This article comes from the news feed 'Campus News'.", note)
        self.assertIn("an edit to those fields lasts only until the next sync", note)

    def test_no_note_for_an_article_written_by_hand_or_from_a_feed_no_longer_set_up(self):
        self.assertNotIn("news feed", self.edit(source="campus").get("note") or "")
        gone = self.edit(source_guid="g2", source="gone", raw_payload={"guid": "g2"})
        self.assertNotIn("news feed", gone.get("note") or "")
