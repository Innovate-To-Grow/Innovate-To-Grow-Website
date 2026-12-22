from unittest.mock import patch
from urllib.parse import urlsplit

from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.core.cache import cache
from django.urls import reverse

from apps.cms.models import CMSEmbedWidget, CMSPage, PageView
from apps.core.models import RequestRateLimitPolicy
from apps.event.tests.helpers.schedules import make_winners_schedule
from apps.mcp_server.models import McpApproval
from apps.mcp_server.services.operations.site import controls
from apps.mcp_server.tests.helpers import make_admin
from apps.projects.models import PastProjectsSheetConfig

from ..workflows import PREVIEW, WorkflowTests, args


class SiteTests(WorkflowTests):
    def test_request_limit_model_validation_and_history(self):
        status = self.inspect("site.limits")
        key = next(iter(status["policies"]))
        before = status["policies"][key]
        self.assertTrue(self.refused("site.set_limit", scope="absent", values={"manual_requests": 10}))
        self.assertTrue(self.refused("site.set_limit", scope=key, values={"bogus": 10}))
        self.assertTrue(self.refused("site.set_limit", scope=key, values={"manual_requests": -1}))
        desired = not before["smart_enabled"]
        self.assertEqual(self.apply("site.set_limit", scope=key, values={"smart_enabled": desired})["changed"], 1)
        self.assertEqual(RequestRateLimitPolicy.for_scope(key).smart_enabled, desired)
        self.assertTrue(LogEntry.objects.filter(user=self.admin, change_message__contains=key).exists())

    def test_dashboard_force_and_auto_sync_intervals(self):
        with patch.object(controls, "get_dashboard_context", return_value={"requests": 7}) as load:
            self.assertEqual(self.inspect("intelligence.usage", force=True)["dashboard"]["requests"], 7)
            load.assert_called_once_with(force=True)
        self.opt_in()
        data = {"auto_sync_enabled": True, "sync_interval_minutes": 12000}
        self.assertIn("No active", self.refused("schedule.auto_sync", **data))
        conf = PastProjectsSheetConfig.objects.create(name="Sync", is_active=True, sheet_id="x" * 35)
        current = make_winners_schedule(is_active=True)
        for name, instance, expected in (("schedule", current, 1440), ("past_projects", conf, 10080)):
            self.apply(name + ".auto_sync", **data)
            instance.refresh_from_db()
            self.assertTrue(instance.auto_sync_enabled)
            self.assertEqual(instance.sync_interval_minutes, expected)
        self.assertIn("Only", self.refused("schedule.source", pk=str(current.pk), values={"name": "X"}))
        self.apply("schedule.source", pk=str(current.pk), values={"sheet_id": "x" * 44})
        current.refresh_from_db()
        self.assertEqual(current.sheet_id, "x" * 44)


class EditorTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.page = CMSPage.objects.create(slug="unpublished", title="New page", route="/unpublished")
        self.pk = str(self.page.pk)

    def test_embed_and_conflict_results_match_views(self):
        self.client.force_login(self.admin)
        routes = self.inspect("cms.embed_options")
        self.assertEqual(
            routes,
            self.client.get(reverse("admin:cms_cmsembedwidget_app_routes")).json()
            | {"operation": "cms.embed_options", "description": routes["description"]},
        )
        data = self.inspect("cms.embed_options", page_id=self.pk)
        self.assertEqual(data["title"], self.page.title)
        self.assertEqual(data["blocks"], [])
        with patch.object(admin.site._registry[CMSEmbedWidget], "has_view_permission", return_value=False):
            self.assertIn("allow", self.fails(PREVIEW, args("cms.embed_options")))
        for source in (self.page.route, "/old"):
            query = {"source_path": source, "destination_path": "/new"}
            expected = self.client.get(reverse("admin:cms_routeredirect_conflict_check"), query).json()
            result = self.inspect("cms.check_redirect", **query)
            self.assertEqual(result["conflicts"], expected["conflicts"])

    def test_unsaved_visual_preview_is_temporary_and_owner_only(self):
        self.assertTrue(self.refused("cms.preview", page={"route": "/untitled"}))
        data = {
            "pk": self.pk,
            "page": {"title": "Draft", "blocks": [{"block_type": "heading", "data": {"text": "Heading"}}]},
        }
        result = self.apply("cms.preview", **data)
        path = urlsplit(result["admin_url"]).path
        self.assertNotIn("cms_preview_token", str(result))
        self.client.force_login(make_admin())
        self.assertEqual(self.client.get(path).status_code, 404)
        self.client.force_login(self.admin)
        response = self.client.get(path)
        self.assertEqual(response.status_code, 302)
        token = response["Location"].split("cms_preview_token=")[1]
        self.assertEqual(cache.get("cms:preview:" + token)["title"], "Draft")
        self.assertNotIn(token, str(McpApproval.objects.get().preview))
        self.page.refresh_from_db()
        self.assertEqual(self.page.title, "New page")
        ma = admin.site._registry[CMSPage]
        with patch.object(ma, "has_change_permission", return_value=False):
            self.assertEqual(self.client.get(path).status_code, 404)
        with patch.object(ma, "get_object", return_value=None):
            self.assertEqual(self.client.get(path).status_code, 404)
        cache.clear()
        self.assertEqual(self.client.get(path).status_code, 404)

    def test_geolocation_does_not_contact_provider_before_review(self):
        view = PageView.objects.create(path="/page")
        self.assertIn("No IP", self.refused("analytics.geolocate", pk=str(view.pk)))
        view.ip_address = "192.0.2.10"
        view.save()
        with patch("requests.get") as lookup:
            lookup.return_value.json.return_value = {"status": "success", "city": "Test"}
            self.inspect("analytics.geolocate", pk=str(view.pk))
            lookup.assert_not_called()
            self.assertEqual(self.apply("analytics.geolocate", pk=str(view.pk))["result"]["city"], "Test")
            lookup.assert_called_once()
