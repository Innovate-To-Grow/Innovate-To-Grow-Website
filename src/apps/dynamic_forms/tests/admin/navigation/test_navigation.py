"""Dynamic Forms in the admin navigation: one CMS sidebar entry lit on every Dynamic Forms page, one tab group over
the four lists, and the heavy routes in their request-limit scopes."""

from django.conf import settings
from django.test import RequestFactory, SimpleTestCase
from django.urls import resolve

from apps.core.services.request_limits.classification.scopes import classify_route

from ..support import AdminCase

FORMS = "/admin/dynamic_forms/dynamicform/"


def _cms_items():
    section = next(s for s in settings.UNFOLD["SIDEBAR"]["navigation"] if s["title"] == "Content Management System")
    return {item["title"]: item for item in section["items"]}


class NavigationSettingsTests(SimpleTestCase):
    def test_sidebar_entry_in_the_cms_section(self):
        item = _cms_items()["Dynamic Forms"]
        self.assertEqual(item["link"], FORMS)
        factory = RequestFactory()
        for path in (FORMS, "/admin/dynamic_forms/dynamicformresponse/", "/admin/dynamic_forms/dynamicformauditevent/"):
            self.assertTrue(item["active"](factory.get(path)), path)
        self.assertFalse(item["active"](factory.get("/admin/cms/cmspage/")))

    def test_tab_group(self):
        group = next(tab for tab in settings.UNFOLD["TABS"] if "dynamic_forms.dynamicform" in tab.get("models", []))
        self.assertEqual([item["title"] for item in group["items"]], ["Forms", "Responses", "Exports", "Audit Log"])
        self.assertEqual(
            group["models"],
            [
                "dynamic_forms.dynamicform",
                "dynamic_forms.dynamicformresponse",
                "dynamic_forms.dynamicformexport",
                "dynamic_forms.dynamicformauditevent",
            ],
        )
        for item in group["items"]:
            with self.subTest(link=item["link"]):
                self.assertNotEqual(resolve(item["link"]).url_name, "catch_all")

    def test_heavy_routes_are_classified(self):
        expected = {
            "admin:dynamic_forms_dynamicformresponse_attachment": "staff-bulk",
            "admin:dynamic_forms_dynamicform_import": "staff-bulk",
            "admin:dynamic_forms_dynamicform_export_design": "staff-bulk",
            "admin:dynamic_forms_dynamicform_preview_definition": "staff-polling",
        }
        for name, scope in expected.items():
            with self.subTest(route=name):
                self.assertEqual(classify_route(None, name, "GET").scope, scope)


class SidebarRenderTests(AdminCase):
    def test_sidebar_and_tabs_render(self):
        page = self.client.get("/admin/dynamic_forms/dynamicformresponse/")
        self.assertContains(page, "Dynamic Forms")
        self.assertContains(page, 'href="/admin/dynamic_forms/dynamicformauditevent/"')
        self.assertContains(page, 'href="/admin/dynamic_forms/dynamicformexport/"')
