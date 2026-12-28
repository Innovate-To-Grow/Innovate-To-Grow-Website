from unittest.mock import patch

from apps.cms.models import CMSBlock, CMSPage, NewsFeedSource, Sponsor, SponsorYear
from apps.mcp_server.models import McpApproval, McpConnection
from apps.mcp_server.tests.cms_tools.base import make_page
from apps.mcp_server.tests.helpers import McpTestClient, make_connection, make_token
from apps.projects.models import Project, Semester

from .. import make_project, make_semester
from . import EXECUTE, WorkflowTests, args, file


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

    def test_merge_invalidates_old_edits_only_on_pages_with_changed_walls(self):
        keep, other, third = (str(Sponsor.objects.create(name=name).pk) for name in ("Keep", "Merge", "Third"))
        draft = make_page("draft-wall", status="draft", bodies=())
        live = make_page("live-wall", bodies=())
        untouched = make_page("other-wall", bodies=())
        for page, index, ids in (
            (draft, 0, [other]),
            (live, 0, [other, third, keep]),
            (live, 1, [third, other]),
            (untouched, 0, [keep]),
        ):
            CMSBlock.objects.create(
                page=page, sort_order=index, block_type="sponsor_custom_wall", data={"sponsor_ids": ids}
            )
        editor = McpTestClient(make_token(make_connection(self.admin, access_level=McpConnection.AccessLevel.WRITE)))
        before, error = editor.call_json("cms_get_page", {"slug": draft.slug})
        self.assertFalse(error, before)
        result = self.apply("sponsor.merge", pks=[keep, other], target=keep)
        self.assertEqual(result["merged"], 1)
        self.assertFalse(Sponsor.objects.filter(pk=other).exists())

        for page, picks in ((draft, [[keep]]), (live, [[keep, third], [third, keep]]), (untouched, [[keep]])):
            with self.subTest(page=page.slug):
                old_version = page.updated_at
                page.refresh_from_db()
                read = self.ok("cms_get_page", {"slug": page.slug})
                self.assertEqual(read["updated_at"], page.updated_at.isoformat())
                self.assertEqual([b["data"]["sponsor_ids"] for b in read["blocks"]], picks)
                if page == untouched:
                    self.assertEqual(page.updated_at, old_version)
                else:
                    self.assertGreater(page.updated_at, old_version)

        message, error = editor.call_json(
            "cms_replace_blocks",
            {"slug": draft.slug, "blocks": before["blocks"], "expected_updated_at": before["updated_at"]},
        )
        self.assertTrue(error, message)
        self.assertIn("changed since you read it", message)
        self.assertEqual(draft.blocks.get().data["sponsor_ids"], [keep])
        self.assertEqual(self.ok("cms_get_page", {"slug": draft.slug})["blocks"][0]["data"]["sponsor_ids"], [keep])

    def test_a_page_edit_invalidates_a_pending_merge_without_losing_the_edit(self):
        keep, other = (str(Sponsor.objects.create(name=name).pk) for name in ("Keep", "Merge"))
        page = make_page("wall", status="draft", bodies=())
        wall = CMSBlock.objects.create(page=page, block_type="sponsor_custom_wall", data={"sponsor_ids": [other]})
        merge = args("sponsor.merge", pks=[keep, other], target=keep)
        proposal = self.ok(EXECUTE, merge)
        self.ok("cms_update_block", {"slug": page.slug, "block_id": str(wall.pk), "data_patch": {"heading": "New"}})
        version = self.ok("cms_get_page", {"slug": page.slug})["updated_at"]

        self.assertIn("reviewed data changed", self.finish(proposal, EXECUTE, merge, fail=True))
        self.assertTrue(Sponsor.objects.filter(pk=other).exists())
        self.assertEqual(page.blocks.get().data, {"sponsor_ids": [other], "heading": "New"})
        self.assertEqual(self.ok("cms_get_page", {"slug": page.slug})["updated_at"], version)
        self.approved(EXECUTE, merge)
        self.assertEqual(page.blocks.get().data, {"sponsor_ids": [keep], "heading": "New"})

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
