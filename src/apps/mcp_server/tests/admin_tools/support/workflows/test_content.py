from unittest.mock import patch

from apps.cms.models import CMSPage, NewsFeedSource, Sponsor, SponsorYear
from apps.mcp_server.models import McpApproval
from apps.projects.models import Project, Semester

from .. import make_project, make_semester
from . import WorkflowTests, file


class ContentTests(WorkflowTests):
    def test_projects_dry_run_import_publish_all_and_reimport(self):
        params = {"csv": file("projects.csv", b"Header\n2026-1 Spring,CAP,1,Students,New app\n"), "publish": False}
        self.assertEqual(self.inspect("projects.import", **params)["created"], 1)
        self.assertFalse(McpApproval.objects.exists())
        self.assertFalse(Semester.objects.exists())
        self.apply("projects.import", **params)
        self.assertFalse(Project.objects.get().semester.is_published)
        self.assertEqual(self.apply("projects.import", **params)["skipped"], 1)
        self.apply("projects.publish_all")
        self.assertTrue(Semester.objects.get().is_published)

    def test_page_import_keeps_real_block_validation_and_persistence(self):
        page = {
            "title": "New",
            "slug": "new",
            "route": "/new",
            "blocks": [{"block_type": "rich_text", "data": {"body_html": "<p>ok</p>"}}],
        }
        before = list(CMSPage.objects.order_by("pk").values())
        result = self.inspect("cms.import", pages=[page])
        self.assertEqual(result["results"][0]["action"], "create")
        self.assertEqual(list(CMSPage.objects.order_by("pk").values()), before)
        self.apply("cms.import", pages=[page])
        self.assertEqual(CMSPage.objects.get(slug="new").blocks.count(), 1)
        self.assertEqual(CMSPage.objects.get(slug="new").status, "draft")
        self.apply("cms.import", pages=[dict(page, status="published")])
        self.assertEqual(CMSPage.objects.get(slug="new").status, "published")
        self.assertIn("distinct slug", self.refused("cms.import", pages=[page, page]))
        invalid = self.inspect("cms.import", pages=[dict(page, blocks=[{"block_type": "invalid"}])])
        self.assertTrue(invalid["results"][0]["errors"])

    def test_scan_and_merge_sponsors(self):
        make_project(make_semester(is_published=True), organization="Published")
        self.assertEqual(self.approved("cms_scan_project_sponsors", {})[1]["sponsors_created"], 1)
        first = Sponsor.objects.get()
        second = Sponsor.objects.create(name="Duplicate")
        self.assertIn("two sponsors", self.refused("sponsor.merge", pks=[str(first.pk)], target=str(first.pk)))
        result = self.apply("sponsor.merge", pks=[str(first.pk), str(second.pk)], target=str(second.pk))
        self.assertEqual(result["merged"], 1)
        self.assertEqual(SponsorYear.objects.get().sponsor, second)

    @patch("apps.mcp_server.services.tools.content.news.sync_feed_sources")
    def test_feed_preview_never_contacts_external_service(self, sync):
        sync.return_value = {"created": 1, "updated": 0, "feed_count": 1, "feeds": []}
        self.assertIn("No active feed", self.fails("cms_sync_news_feeds"))
        feed = NewsFeedSource.objects.create(name="News", source_key="source", feed_url="https://example.org/rss")
        self.assertEqual(self.ok("cms_sync_news_feeds")["preview"]["feeds"], ["News"])
        sync.assert_not_called()
        _, result = self.approved("cms_sync_news_feeds", {"source_id": str(feed.pk)})
        self.assertEqual(result["created"], 1)
        sync.assert_called_once_with([feed])
