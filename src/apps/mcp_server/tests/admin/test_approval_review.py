"""From a real MCP tool call to the same decision and audit pages an Admin sees."""

from django.test import override_settings

from apps.cms.models import CMSPage, SiteSettings
from apps.mcp_server.models import McpApproval, McpCallLog
from apps.mcp_server.services.tools.core.approvals import ADMIN_REVIEW
from apps.mcp_server.tests.admin_tools.support import AdminToolTestCase, make_semester
from apps.mcp_server.tests.cms_tools.base import make_page

from .approvals_base import CHANGELIST, change_url, decide_url


@override_settings(ADMIN_REQUIRE_CONFIRMATION=True)
class ReviewTests(AdminToolTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)

    def review(self, tool, arguments):
        result = self.ok(tool, arguments)
        self.assertEqual(result["status"], "approval_required")
        self.assertNotIn(ADMIN_REVIEW, result["preview"])
        row = McpApproval.objects.get(pk=result["approval_id"])
        response = self.client.get(decide_url(row))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<details class="mcp-technical">')
        self.assertNotContains(response, ADMIN_REVIEW)
        self.assertNotIn(ADMIN_REVIEW, row.request_call.result_summary)
        return row, response

    def test_draft_details_are_visible_without_json_and_only_the_client_can_create_it(self):
        data = {
            "slug": "spring",
            "route": "/spring",
            "title": "Spring showcase",
            "blocks": [{"block_type": "rich_text", "data": {"body_html": "<p>Doors open at nine.</p>"}}],
        }
        row, response = self.review("cms_create_page", data)
        visible, technical = response.content.decode().split('<details class="mcp-technical">')
        expected = ("Create a draft page", "Spring showcase", "/spring", "Rich text", "Doors open at nine.")
        for text in (*expected, "Approve draft"):
            self.assertIn(text, visible)
        self.assertNotIn("cms_create_page", visible)
        self.assertIn("cms_create_page", technical)
        self.assertNotIn('name="confirmation_word"', visible)
        self.assertNotIn("<p>Doors open at nine.</p>", visible)
        self.assertFalse(CMSPage.objects.filter(slug="spring").exists())
        inbox = self.client.get(CHANGELIST)
        self.assertContains(inbox, decide_url(row))
        self.assertContains(inbox, "Spring showcase")
        history = self.client.post(decide_url(row), {"decision": "approve"}, follow=True)
        self.assertContains(history, "Waiting for the AI client")
        self.assertNotContains(history, 'name="decision"')
        self.assertNotContains(self.client.get(CHANGELIST), decide_url(row))
        self.assertFalse(CMSPage.objects.filter(slug="spring").exists())
        self.ok("cms_create_page", data)
        page = CMSPage.objects.get(slug="spring")
        self.assertEqual(page.status, "draft")
        self.assertEqual(page.blocks.get().data, data["blocks"][0]["data"])
        self.assertContains(self.client.get(change_url(row)), "This approval has been used")

    def test_page_edits_compare_the_reviewed_values_and_do_not_send_old_values_to_the_client(self):
        page = make_page("earlier", status="draft")
        data = {"page_id": str(page.pk), "fields": {"title": "Proposed"}}
        row, response = self.review("cms_update_page", data)
        self.assertNotContains(response, 'name="confirmation_word"')
        self.assertNotIn("Earlier", str(self.ok("cms_update_page", data)))
        self.assertNotIn("Earlier", row.request_call.result_summary)
        CMSPage.objects.filter(pk=page.pk).update(title="Newer title")
        for url in (decide_url(row), change_url(row)):
            frozen = self.client.get(url)
            for text in ("When requested", "Earlier", "Proposed"):
                self.assertContains(frozen, text)
            self.assertNotContains(frozen, "Newer title")
        self.client.post(decide_url(row), {"decision": "approve"})
        self.assertIn("reviewed data changed", self.fails("cms_update_page", data))
        for url in (decide_url(row), change_url(row)):
            invalidated = self.client.get(url)
            self.assertContains(invalidated, "check the latest data")
            self.assertNotContains(invalidated, "The time limit passed")
        page.refresh_from_db()
        self.assertEqual(page.title, "Newer title")

    def test_publishing_and_unpublishing_still_need_confirmation(self):
        for old, new, title in (("published", "draft", "Unpublish page"), ("draft", "published", "Publish page")):
            page = make_page(old, status=old)
            row, response = self.review("cms_update_page", {"page_id": str(page.pk), "fields": {"status": new}})
            self.assertContains(response, title)
            self.assertContains(response, 'name="confirmation_word"')
            self.client.post(decide_url(row), {"decision": "approve", "ordinary_save": True})
            row.refresh_from_db()
            self.assertTrue(row.is_open)
            page.refresh_from_db()
            self.assertEqual(page.status, old)

    def test_ordinary_form_shows_previous_and_validated_values(self):
        semester = make_semester(is_published=False)
        data = {"model": "projects.Semester", "pk": str(semester.pk), "values": {"year": 2037}}
        row, response = self.review("update_record", data)
        change = response.context["review"]["comparisons"][0]
        self.assertEqual((change["before"]["text"], change["after"]["text"]), (str(semester.year), "2037"))
        self.assertNotContains(response, 'name="confirmation_word"')
        self.client.post(decide_url(row), {"decision": "deny"})
        self.assertIn("denied", self.fails("update_record", data))
        self.assertFalse(McpCallLog.objects.filter(tool="update_record", status="success").exists())

    def test_live_block_patch_and_replacement_include_deletions_and_untrusted_links_as_text(self):
        page = make_page(bodies=("Our original introduction",))
        block = page.blocks.get()
        block.data["removed"] = "Old label"
        block.save()
        args = {"page_id": str(page.pk), "block_id": str(block.pk)}
        html = '<p>New introduction</p><a href="https://example.org/info">Read more</a>'
        for mode in ("data_patch", "data"):
            row, response = self.review("cms_update_block", {**args, mode: {"body_html": html}})
            self.assertContains(response, "Our original introduction")
            self.assertContains(response, "New introduction")
            self.assertContains(response, "Links and embedded resources")
            self.assertNotContains(response, '<a href="https://example.org/info">')
            self.assertContains(response, 'name="confirmation_word"')
            self.assertNotIn("Our original introduction", row.request_call.result_summary)
            if mode == "data":
                self.assertContains(response, "Old label")
                self.assertContains(response, "Removed")
            else:
                self.assertNotContains(response, "Old label")

    def test_live_reorder_describes_positions_and_labels(self):
        page = make_page(bodies=("One", "Two"))
        first, second = page.blocks.order_by("sort_order")
        first.admin_label = "Introduction"
        first.save()
        order = [str(second.pk), str(first.pk)]
        _, response = self.review("cms_move_blocks", {"page_id": str(page.pk), "order": order})
        change = response.context["review"]["comparisons"][0]
        self.assertEqual(change["before"]["rows"][0]["text"], "#1 · Introduction")
        self.assertEqual(change["after"]["rows"][1]["text"], "#1 · Introduction")
        self.assertEqual(change["after"]["rows"][0]["text"], "#2 · Rich Text")

    def test_live_block_label_only_and_page_route_edits(self):
        page = make_page(bodies=("Unchanged paragraph",))
        args = {"page_id": str(page.pk), "block_id": str(page.blocks.get().pk), "admin_label": "Welcome"}
        _, response = self.review("cms_update_block", args)
        self.assertContains(response, "Admin label")
        self.assertContains(response, "Welcome")
        self.assertNotContains(response, "Unchanged paragraph")
        _, response = self.review("cms_update_page", {"page_id": str(page.pk), "fields": {"route": "/new-about"}})
        self.assertContains(response, "Redirect the old URL")
        self.assertContains(response, "/new-about")

    def test_deletion_identifies_page_and_impact_and_cannot_be_approved_by_one_click(self):
        page = make_page("retired", status="draft")
        row, response = self.review("cms_delete_page", {"page_id": str(page.pk)})
        for text in ("Delete page", "Retired", "/retired", "3 content blocks", "Approve deletion", "formnovalidate"):
            self.assertContains(response, text)
        self.client.post(decide_url(row), {"decision": "approve", "ordinary_save": "true"})
        row.refresh_from_db()
        self.assertTrue(row.is_open)
        self.client.post(decide_url(row), {"decision": "deny"})
        self.assertContains(self.client.get(decide_url(row)), "This request was denied")
        self.assertEqual(page.blocks.count(), 3)

    def test_known_design_tokens_are_reviewable_without_unmasking_credentials(self):
        settings = SiteSettings.load()
        args = {"model": "cms.SiteSettings", "pk": str(settings.pk), "values": {"token__colors__primary": "#abcdef"}}
        row, page = self.review("update_record", args)
        self.assertNotIn("token__colors__", page.content.decode().split('<details class="mcp-technical">')[0])
        self.assertFalse(page.context["review"]["target"])
        self.assertContains(page, "Colors primary")
        self.assertContains(page, "#abcdef")
        self.assertContains(page, 'name="confirmation_word"')
        row.preview["design_changes"]["token__private__key"] = "do-not-show"
        row.arguments["values"]["api_token"] = "do-not-show"
        row.save()
        self.assertNotContains(self.client.get(decide_url(row)), "do-not-show")

    def test_related_records_are_reviewable_before_saving_the_event(self):
        args = {
            "model": "event.Event",
            "values": {
                "name": "Spring Expo",
                "slug": "spring-expo",
                "date": "2027-05-01",
                "end_date": "2027-05-01",
                "location": "UC Merced",
                "description": "Expo day",
            },
            "inlines": {
                "event.Ticket": [{"values": {"name": "General admission", "order": 1}}],
                "event.Question": [{"values": {"text": "Dietary needs?", "is_required": True}}],
            },
        }
        _, page = self.review("create_record", args)
        self.assertEqual(page.context["review"]["target"], "Spring Expo")
        visible = page.content.decode().split('<details class="mcp-technical">')[0]
        for text in ("Related records", "General admission", "Dietary needs?", "Spring Expo", "UC Merced"):
            self.assertIn(text, visible)
        self.assertNotIn("event.Ticket", visible)
