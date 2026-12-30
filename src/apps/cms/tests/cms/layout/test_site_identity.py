"""The same layout serves the header, app pages, document head and footer."""

from django.core.cache import cache

from apps.cms.admin.layout.site_settings import SiteSettingsForm
from apps.cms.models import CMSAsset, CMSPage, Menu, SiteSettings
from apps.cms.views.layout import LAYOUT_CACHE_KEY

from .base import LayoutTestCase


class PublicSiteTests(LayoutTestCase):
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
