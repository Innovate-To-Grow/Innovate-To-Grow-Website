import json

from django.core.exceptions import ValidationError

from apps.cms.admin.cms.embed.widget import CMSEmbedWidgetAdminForm
from apps.cms.admin.layout.route_options import build_route_editor_context
from apps.cms.models import AppPageContent, CMSPage, SiteSettings

from .base import LayoutTestCase


class AppPageTests(LayoutTestCase):
    def test_blank_organization_preserves_the_seeded_project_descriptions(self):
        site = SiteSettings.load()
        site.organization_name = ""
        site.save()
        public = self.layout()["site"]
        self.assertEqual(public["organization_name"], "")
        for route in ("/current-projects", "/presenting-teams", "/past-projects", "/all-projects"):
            with self.subTest(route=route):
                description = public["app_pages"][route]["meta_description"]
                self.assertIn("at UC Merced", description)
                self.assertNotIn("{organization_name}", description)

    def test_app_page_edits_refresh_layout_placeholders_and_the_menu_picker(self):
        copy, _ = AppPageContent.objects.update_or_create(
            route="/news",
            defaults={
                "title": "Newsroom",
                "intro": "{site_name} at {organization_name}",
                "empty_message": "Nothing from {site_short_name} yet.",
                "section_note": "Never show a subscription note on a news page.",
                "meta_description": "Visit {site_name}",
            },
        )
        settings = SiteSettings.load()
        settings.organization_name = "City College"
        settings.site_name = "Program"
        settings.save()
        self.assertEqual(
            self.layout()["site"]["app_pages"]["/news"],
            {
                "title": "Newsroom",
                "intro": "Program at City College",
                "meta_description": "Visit Program",
                "empty_message": "Nothing from I2G yet.",
            },
        )
        with self.captureOnCommitCallbacks(execute=True):
            copy.title = "Stories"
            copy.intro = ""
            copy.save()
        current = self.layout()["site"]["app_pages"]["/news"]
        self.assertEqual(current["title"], "Stories")
        self.assertEqual(current["intro"], "")
        choices = json.loads(build_route_editor_context()["app_routes_json"])
        self.assertEqual(next(item["title"] for item in choices if item["url"] == "/news"), "Stories")
        widget_choices = dict(CMSEmbedWidgetAdminForm().fields["app_route"].choices)
        self.assertEqual(widget_choices["/news"], "Stories (/news)")
        self.assertNotIn("/event", widget_choices)
        with self.captureOnCommitCallbacks(execute=True):
            settings.site_name = "Design"
            settings.save()
        self.assertEqual(self.layout()["site"]["app_pages"]["/news"]["meta_description"], "Visit Design")
        with self.captureOnCommitCallbacks(execute=True):
            copy.delete()
        self.assertNotIn("/news", self.layout()["site"]["app_pages"])

    def test_app_page_choices_cannot_take_over_cms_or_account_routes(self):
        for path in ("/event", "/acknowledgement", "/login", "/account"):
            with self.subTest(path=path), self.assertRaises(ValidationError):
                AppPageContent(route=path, title="Test").full_clean()
        AppPageContent.objects.create(route="/account", title="Unknown")
        self.assertNotIn("/account", self.layout()["site"]["app_pages"])

    def test_published_cms_titles_win_for_cms_backed_widget_paths(self):
        page, _ = CMSPage.objects.update_or_create(
            route="/event", defaults={"title": "Showcase", "slug": "showcase", "status": "published"}
        )
        context = build_route_editor_context()
        self.assertNotIn("/event", {entry["url"] for entry in json.loads(context["app_routes_json"])})
        self.assertIn({"url": "/event", "title": "Showcase"}, json.loads(context["cms_routes_json"]))
        page.status = "draft"
        page.save()
        context = build_route_editor_context()
        for key in ("app_routes_json", "cms_routes_json"):
            self.assertNotIn("/event", {item["url"] for item in json.loads(context[key])})

    def test_page_sections_follow_the_archive_title_and_site_short_name(self):
        AppPageContent.objects.update_or_create(route="/past-projects", defaults={"title": "Prior work"})
        AppPageContent.objects.update_or_create(
            route="/current-projects",
            defaults={
                "title": "This term",
                "empty_message": "Try {past_projects_title} at {site_short_name}. Keep {other}.",
            },
        )
        site = SiteSettings.load()
        site.site_name = "Fair"
        site.site_short_name = ""
        site.save()
        page = self.layout()["site"]["app_pages"]["/current-projects"]
        self.assertEqual(page["empty_message"], "Try Prior work at Fair. Keep {other}.")
        self.assertNotIn("section_note", page)
        with self.captureOnCommitCallbacks(execute=True):
            AppPageContent.objects.get(route="/past-projects").delete()
        page = self.layout()["site"]["app_pages"]["/current-projects"]
        self.assertEqual(page["empty_message"], "Try Past Projects at Fair. Keep {other}.")
