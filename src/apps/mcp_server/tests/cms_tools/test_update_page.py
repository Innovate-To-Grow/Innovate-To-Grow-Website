"""cms_update_page: the admin change form's rules, route changes with redirects, history and rollback snapshot."""

from unittest.mock import patch

from django.contrib.admin.models import CHANGE

from apps.cms.admin.cms.cms_page import CMSPageAdmin
from apps.cms.models import CMSPage, RouteRedirect
from apps.mcp_server.models import McpApproval, McpCallLog, McpChange, McpConnection

from ..helpers import McpTestClient, make_connection, make_token
from .base import CmsToolTestCase, make_page


class UpdatePageTests(CmsToolTestCase):
    def setUp(self):
        super().setUp()
        self.page = make_page("about")

    def test_changes_fields_and_writes_history_and_a_rollback_snapshot(self):
        data = self.approved("cms_update_page", slug="about", fields={"title": "About I2G", "sort_order": 4})

        self.page.refresh_from_db()
        self.assertEqual((self.page.title, self.page.sort_order), ("About I2G", 4))
        self.assertEqual(sorted(data["changed_fields"]), ["sort_order", "title"])
        self.assertEqual(data["page"]["title"], "About I2G")
        entry = self.last_log_entry(self.page)
        self.assertEqual((entry.action_flag, entry.user_id), (CHANGE, self.admin.pk))
        self.assertIn("Title", entry.change_message)
        change = self.last_change()
        self.assertEqual((change.operation, change.object_pk), ("update", str(self.page.pk)))
        self.assertEqual(change.before[0]["fields"]["title"], "About")
        self.assertEqual(change.after[0]["fields"]["title"], "About I2G")
        self.assertEqual(self.models_in(change.before).count("cms.cmsblock"), 3)
        self.assertEqual(self.last_call().reversibility, McpCallLog.Reversibility.FULL)

    def test_route_change_keeps_the_old_url_as_a_redirect_by_default_for_a_published_page(self):
        self.approved("cms_update_page", page_id=str(self.page.pk), fields={"route": "/about-us"})

        self.page.refresh_from_db()
        self.assertEqual(self.page.route, "/about-us")
        redirect = RouteRedirect.objects.get(source_path="/about")
        self.assertEqual(redirect.destination_path, "/about-us")
        change = self.last_change()
        self.assertNotIn("cms.routeredirect", self.models_in(change.before))
        self.assertIn("cms.routeredirect", self.models_in(change.after))

    def test_route_change_without_redirect_when_asked(self):
        self.approved(
            "cms_update_page", slug="about", fields={"route": "/about-us"}, keep_previous_url_as_redirect=False
        )

        self.assertEqual(CMSPage.objects.get(pk=self.page.pk).route, "/about-us")
        self.assertFalse(RouteRedirect.objects.filter(source_path="/about").exists())

    def test_inbound_redirects_follow_the_route_and_are_snapshotted(self):
        RouteRedirect.objects.create(source_path="/team", destination_path="/about", is_active=True)

        self.approved(
            "cms_update_page", slug="about", fields={"route": "/about-us"}, keep_previous_url_as_redirect=False
        )

        self.assertEqual(RouteRedirect.objects.get(source_path="/team").destination_path, "/about-us")
        before = [r for r in self.last_change().before if r["model"] == "cms.routeredirect"]
        self.assertEqual(before[0]["fields"]["destination_path"], "/about")

    def test_unpublishing_is_a_status_change(self):
        self.approved("cms_update_page", slug="about", fields={"status": "draft"})

        self.page.refresh_from_db()
        self.assertEqual(self.page.status, "draft")

    def test_unpublishing_or_moving_a_published_page_waits_for_an_approval(self):
        data = self.call(
            "cms_update_page",
            slug="about",
            fields={"status": "archived", "route": "/old-about"},
            keep_previous_url_as_redirect=False,
        )

        self.assertEqual(data["status"], "approval_required")
        self.assertIn("Takes a published page off the public site.", data["reason"])
        self.assertIn("Moves a published page to another URL.", data["reason"])
        changes = data["preview"]["changes"]
        self.assertEqual(changes["status"], {"from": "published", "to": "archived"})
        self.assertEqual(changes["route"], {"from": "/about", "to": "/old-about"})
        self.assertFalse(data["preview"]["keep_previous_url_as_redirect"])
        page = CMSPage.objects.get(pk=self.page.pk)
        self.assertEqual((page.status, page.route), ("published", "/about"))
        self.assertFalse(McpChange.objects.exists())

    def test_a_write_connection_cannot_take_a_page_off_the_site(self):
        connection = make_connection(self.admin, access_level=McpConnection.AccessLevel.WRITE)
        data, is_error = McpTestClient(make_token(connection)).call_json(
            "cms_update_page", {"slug": "about", "fields": {"status": "draft"}}
        )

        self.assertTrue(is_error)
        self.assertIn("Nothing was changed. This change is destructive", data)
        self.assertEqual(CMSPage.objects.get(pk=self.page.pk).status, "published")
        self.assertEqual(self.last_call().status, McpCallLog.Status.DENIED)

    def test_editing_drafts_is_ordinary_and_publication_needs_approval(self):
        draft = make_page("news", status="draft")
        self.call("cms_update_page", slug="news", fields={"route": "/latest-news"})
        data = self.approved("cms_update_page", slug="news", fields={"status": "published"})

        self.assertEqual(data["page"]["status"], "published")
        draft.refresh_from_db()
        self.assertEqual((draft.route, draft.status), ("/latest-news", "published"))

    def test_repeating_a_draft_edit_preserves_the_page_version(self):
        make_page("draft", status="draft")
        params = {"slug": "draft", "fields": {"title": "New title"}}
        saved = self.call("cms_update_page", **params)
        replied = self.call("cms_update_page", **params)

        self.assertEqual(replied["changed_fields"], [])
        self.assertEqual(replied["page"]["updated_at"], saved["page"]["updated_at"])
        self.assertEqual(McpChange.objects.count(), 1)

    def test_repeating_publication_does_not_request_another_approval(self):
        make_page("draft", status="draft")
        params = {"slug": "draft", "fields": {"status": "published"}}
        published = self.approved("cms_update_page", **params)
        replied = self.call("cms_update_page", **params)

        self.assertEqual(replied["changed_fields"], [])
        self.assertEqual(replied["page"]["status"], "published")
        self.assertEqual(replied["page"]["updated_at"], published["page"]["updated_at"])
        self.assertEqual(McpApproval.objects.count(), 1)

    def test_form_errors_refuse_the_change(self):
        make_page("contact")
        message = self.call_error("cms_update_page", slug="about", fields={"route": "/contact", "title": ""})

        self.assertIn("The page was not saved", message)
        self.assertIn("route:", message)
        self.assertIn("title:", message)
        self.page.refresh_from_db()
        self.assertEqual(self.page.route, "/about")

    def test_keeping_a_redirect_needs_the_page_to_stay_published(self):
        message = self.call_error(
            "cms_update_page",
            slug="about",
            fields={"route": "/about-us", "status": "draft"},
            keep_previous_url_as_redirect=True,
        )

        self.assertIn("must remain published", message)

    def test_a_page_an_active_redirect_targets_cannot_be_unpublished(self):
        RouteRedirect.objects.create(source_path="/team", destination_path="/about", is_active=True)

        message = self.call_error("cms_update_page", slug="about", fields={"status": "draft"})

        self.assertIn("status: Page cannot be unpublished", message)

    def test_slug_is_read_only_once_published(self):
        message = self.call_error("cms_update_page", slug="about", fields={"slug": "about-2"})

        self.assertIn("slug: read-only", message)

    def test_argument_errors(self):
        self.assertIn("at least one", self.call_error("cms_update_page", slug="about", fields={}))
        self.assertIn(
            "Unknown page fields: blocks", self.call_error("cms_update_page", slug="about", fields={"blocks": []})
        )

    def test_a_stale_read_is_refused(self):
        message = self.call_error(
            "cms_update_page", slug="about", fields={"title": "X"}, expected_updated_at="2020-01-01T00:00:00+00:00"
        )
        self.assertIn("changed since you read it", message)

        fresh = self.page.updated_at.isoformat()
        self.call("cms_update_page", slug="about", fields={"title": "X"}, expected_updated_at=fresh)

    def test_refused_without_change_permission(self):
        with patch.object(CMSPageAdmin, "has_change_permission", return_value=False):
            message = self.call_error("cms_update_page", slug="about", fields={"title": "X"})

        self.assertIn("does not allow you to change", message)
        self.assertEqual(self.last_call().status, McpCallLog.Status.DENIED)

    def test_a_read_only_connection_cannot_write(self):
        connection = make_connection(self.admin, access_level=McpConnection.AccessLevel.READ)
        data, is_error = McpTestClient(make_token(connection)).call_json(
            "cms_update_page", {"slug": "about", "fields": {"title": "X"}}
        )

        self.assertTrue(is_error)
        self.assertEqual(CMSPage.objects.get(pk=self.page.pk).title, "About")
