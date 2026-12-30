"""The same layout serves the header, app pages, document head and footer."""

import json

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase
from rest_framework.test import APIClient

from apps.cms.admin.cms.embed.widget import CMSEmbedWidgetAdminForm
from apps.cms.admin.layout.route_options import build_route_editor_context
from apps.cms.admin.layout.site_settings import SiteSettingsForm
from apps.cms.models import AppPageContent, CMSAsset, CMSPage, Menu, SiteSettings
from apps.cms.views.layout import LAYOUT_CACHE_KEY


class PublicSiteTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.client = APIClient()

    def layout(self):
        response = self.client.get("/layout/")
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_defaults_without_a_settings_row_or_a_current_cache_entry(self):
        SiteSettings.objects.all().delete()
        cache.set(LAYOUT_CACHE_KEY, {"menus": [], "header_links": [], "footer": None})
        payload = self.layout()
        self.assertEqual(payload["site"]["site_name"], "Innovate to Grow")
        self.assertEqual(payload["site"]["site_short_name"], "I2G")
        self.assertEqual(payload["site"]["privacy_route"], "/privacy")
        self.assertEqual(payload["site"]["organization_privacy_url"], "https://www.ucmerced.edu/privacy-statement")
        self.assertEqual(payload["site"]["organization_url"], "https://www.ucmerced.edu")
        self.assertEqual(payload["site"]["compact_logo_url"], "")
        self.assertTrue(payload["site"]["show_header_date"])
        self.assertIsNone(payload["header_menu_id"])
        self.assertFalse(SiteSettings.objects.exists())

    def test_site_details_and_assets_follow_edits_and_do_not_leak_other_settings(self):
        logo = CMSAsset.objects.create(name="Badge", file="cms/assets/badge.PNG")
        settings = SiteSettings.load()
        settings.site_name = "Student fair"
        settings.organization_name = "City College"
        settings.organization_url = ""
        settings.show_header_date = False
        settings.custom_css = ".hidden {display: none}"
        settings.site_icon = settings.organization_logo = settings.site_logo = settings.compact_logo = logo
        settings.save()

        public = self.layout()["site"]
        self.assertEqual(public["site_name"], "Student fair")
        self.assertFalse(public["show_header_date"])
        self.assertEqual(public["organization_name"], "City College")
        self.assertEqual(public["organization_url"], "")
        self.assertNotIn("custom_css", public)
        self.assertNotIn("design_tokens", public)
        self.assertNotIn("homepage_page", public)
        self.assertNotIn("site_logo", public)
        for name in ("site_logo_url", "compact_logo_url", "organization_logo_url", "site_icon_url"):
            self.assertEqual(public[name], logo.public_url)
        with self.captureOnCommitCallbacks(execute=True):
            logo.file = "cms/assets/new.svg"
            logo.save()
        self.assertEqual(self.layout()["site"]["compact_logo_url"], logo.public_url)
        with self.captureOnCommitCallbacks(execute=True):
            logo.file = "cms/assets/replaced.pdf"
            logo.save()
        self.assertEqual(self.layout()["site"]["site_icon_url"], "")
        with self.captureOnCommitCallbacks(execute=True):
            logo.delete()
        self.assertEqual(self.layout()["site"]["compact_logo_url"], "")

    def test_menu_selection_survives_rename_falls_back_on_deactivation_and_returns(self):
        first = Menu.objects.create(name="default", display_name="A")
        selected = Menu.objects.create(name="custom", display_name="B")
        settings = SiteSettings.load()
        settings.header_menu = selected
        settings.save()
        self.assertEqual(self.layout()["header_menu_id"], str(selected.pk))
        with self.captureOnCommitCallbacks(execute=True):
            selected.name = "renamed-footer"
            selected.save()
        self.assertEqual(self.layout()["header_menu_id"], str(selected.pk))
        with self.captureOnCommitCallbacks(execute=True):
            selected.is_active = False
            selected.save()
        self.assertEqual(self.layout()["header_menu_id"], str(first.pk))
        self.assertIn(selected, SiteSettingsForm(instance=settings).fields["header_menu"].queryset)
        with self.captureOnCommitCallbacks(execute=True):
            selected.is_active = True
            selected.save()
        self.assertEqual(self.layout()["header_menu_id"], str(selected.pk))

    def test_admin_only_allows_images_published_index_and_web_links(self):
        document = CMSAsset.objects.create(name="Brochure", file="cms/assets/guide.pdf")
        image = CMSAsset.objects.create(name="Logo", file="cms/assets/main.webp")
        draft = CMSPage.objects.create(slug="history", title="Event history", route="/history")
        form = SiteSettingsForm(
            data={
                "organization_logo": document.pk,
                "site_logo": image.pk,
                "event_archive_index": draft.pk,
                "privacy_page": draft.pk,
                "organization_url": "ftp://example.org/",
                "organization_privacy_url": "http://example.org/notice",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertEqual(
            set(form.errors),
            {
                "organization_logo",
                "organization_url",
                "event_archive_index",
                "privacy_page",
                "organization_privacy_url",
            },
        )
        self.assertNotIn(document, form.fields["compact_logo"].queryset)
        self.assertIn(image, form.fields["compact_logo"].queryset)

    def test_archive_index_never_exposes_drafts(self):
        page = CMSPage.objects.create(slug="history", title="Event history", route="/history", status="published")
        settings = SiteSettings.load()
        settings.event_archive_index = page
        settings.save()
        self.assertEqual(self.layout()["site"]["event_archive_index"], {"title": "Event history", "route": "/history"})
        with self.captureOnCommitCallbacks(execute=True):
            page.status = "draft"
            page.save()
        self.assertIsNone(self.layout()["site"]["event_archive_index"])
        self.assertIn(page, SiteSettingsForm(instance=settings).fields["event_archive_index"].queryset)

    def test_privacy_link_follows_public_page_changes_and_falls_back_when_offline(self):
        page = CMSPage.objects.create(slug="policy", title="Notice", route="/policies/notice", status="published")
        settings = SiteSettings.load()
        settings.site_short_name = "Fair"
        settings.privacy_page = page
        settings.organization_privacy_url = "https://college.example.org/privacy"
        settings.save()
        public = self.layout()["site"]
        self.assertEqual(public["site_short_name"], "Fair")
        self.assertEqual(public["privacy_route"], "/policies/notice")
        self.assertEqual(public["organization_privacy_url"], settings.organization_privacy_url)
        with self.captureOnCommitCallbacks(execute=True):
            page.route = "/updated-notice"
            page.save()
        self.assertEqual(self.layout()["site"]["privacy_route"], "/updated-notice")
        with self.captureOnCommitCallbacks(execute=True):
            page.status = "draft"
            page.save()
        self.assertEqual(self.layout()["site"]["privacy_route"], "/privacy")
        self.assertIn(page, SiteSettingsForm(instance=settings).fields["privacy_page"].queryset)
        with self.captureOnCommitCallbacks(execute=True):
            page.delete()
        settings.refresh_from_db()
        self.assertIsNone(settings.privacy_page_id)
        self.assertEqual(self.layout()["site"]["privacy_route"], "/privacy")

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
