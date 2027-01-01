"""Tests for the SiteSettings admin: homepage form, display columns, cache busting on save."""

from unittest.mock import patch

from django.contrib.admin.sites import AdminSite
from django.test import RequestFactory, TestCase

from apps.cms.admin.layout.site_settings import SiteSettingsAdmin, SiteSettingsForm
from apps.cms.models import CMSAsset, CMSPage, SiteSettings
from apps.event.tests.helpers import make_admin, make_member


class SiteSettingsFormTests(TestCase):
    def setUp(self):
        self.published = CMSPage.objects.create(slug="home", route="/home", title="Home", status="published")
        self.draft = CMSPage.objects.create(slug="draft", route="/draft", title="Draft", status="draft")

    def test_queryset_limited_to_published_pages(self):
        form = SiteSettingsForm()
        qs = form.fields["homepage_page"].queryset
        self.assertIn(self.published, qs)
        self.assertNotIn(self.draft, qs)
        # The styling class for Unfold controls is applied.
        self.assertIn("border-base-200", form.fields["homepage_page"].widget.attrs["class"])

    def test_existing_non_image_can_be_retained_or_cleared_but_not_newly_selected(self):
        logo = CMSAsset.objects.create(name="Original badge", file="cms/assets/badge.png")
        settings = SiteSettings.load()
        settings.site_logo = logo
        settings.save()
        CMSAsset.objects.filter(pk=logo.pk).update(file="cms/assets/guide.pdf")
        settings.refresh_from_db()
        self.assertIn("Original badge", str(SiteSettingsForm(instance=settings)["site_logo"]))
        data = {"site_name": "New name", "site_logo": str(logo.pk)}
        form = SiteSettingsForm(data=data, instance=settings)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        settings.refresh_from_db()
        self.assertEqual(settings.site_name, "New name")
        self.assertEqual(settings.site_logo_id, logo.pk)
        self.assertEqual(settings.site_logo.image_url, "")
        partial = SiteSettingsForm(data={"site_name": "Renamed again"}, instance=settings)
        self.assertTrue(partial.is_valid(), partial.errors)
        self.assertEqual(partial.save().site_logo_id, logo.pk)
        invalid = SiteSettingsForm(data={**data, "site_icon": str(logo.pk)}, instance=settings)
        self.assertEqual(set(invalid.errors), {"site_icon"})
        form = SiteSettingsForm(data={**data, "site_logo": ""}, instance=settings)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.save().site_logo_id)
        self.assertIn("site_logo", SiteSettingsForm(data=data, instance=settings).errors)

    def test_queryset_includes_current_selection_even_if_unpublished(self):
        settings_obj = SiteSettings.load()
        # Assign a draft page directly so the form must surface it in the queryset.
        settings_obj.homepage_page = self.draft
        settings_obj.save()

        form = SiteSettingsForm(instance=settings_obj)
        qs = form.fields["homepage_page"].queryset
        self.assertIn(self.draft, qs)
        self.assertIn(self.published, qs)

    def test_clean_homepage_page_accepts_published(self):
        form = SiteSettingsForm(data={"homepage_page": str(self.published.pk), "design_tokens": '{"colors": {}}'})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["homepage_page"], self.published)

    def test_clean_homepage_page_rejects_unpublished(self):
        # Force a draft page into the queryset so field validation passes and
        # clean_homepage_page is the gate that rejects it.
        settings_obj = SiteSettings.load()
        settings_obj.homepage_page = self.draft
        settings_obj.save()

        form = SiteSettingsForm(
            instance=settings_obj,
            data={"homepage_page": str(self.draft.pk), "design_tokens": '{"colors": {}}'},
        )
        self.assertFalse(form.is_valid())
        self.assertIn("homepage_page", form.errors)
        self.assertIn("published CMS page", form.errors["homepage_page"][0])

    def test_clean_homepage_page_allows_empty(self):
        form = SiteSettingsForm(data={"design_tokens": '{"colors": {}}'})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.cleaned_data["homepage_page"])


class SiteSettingsCustomCssFormTests(TestCase):
    def test_valid_custom_css_is_kept(self):
        css = ".site-header-band { background: #0f2d52; }"
        form = SiteSettingsForm(data={"design_tokens": '{"colors": {}}', "custom_css": css})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["custom_css"], css)

    def test_broken_custom_css_is_refused_with_every_problem(self):
        form = SiteSettingsForm(
            data={"design_tokens": '{"colors": {}}', "custom_css": '@import url("x.css");\n.a {\n  color: red;\n'}
        )
        self.assertFalse(form.is_valid())
        self.assertEqual(
            form.errors["custom_css"],
            ["Line 2, column 4: this { is never closed.", "Line 1, column 1: @import is not allowed in custom CSS."],
        )


class SiteSettingsAdminDisplayTests(TestCase):
    def setUp(self):
        self.admin = SiteSettingsAdmin(SiteSettings, AdminSite())
        self.page = CMSPage.objects.create(slug="home", route="/home", title="Home", status="published")

    def test_homepage_page_display_with_page(self):
        settings_obj = SiteSettings.load()
        settings_obj.homepage_page = self.page
        settings_obj.save()
        self.assertEqual(self.admin.homepage_page_display(settings_obj), "Home (/home)")

    def test_homepage_page_display_fallback(self):
        settings_obj = SiteSettings.load()
        self.assertEqual(self.admin.homepage_page_display(settings_obj), "Fallback to /")

    def test_homepage_route_display_delegates_to_model(self):
        settings_obj = SiteSettings.load()
        settings_obj.homepage_page = self.page
        settings_obj.save()
        self.assertEqual(self.admin.homepage_route_display(settings_obj), "/home")


class SiteSettingsAdminSaveTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.admin = SiteSettingsAdmin(SiteSettings, AdminSite())

    def test_save_model_busts_layout_cache(self):
        settings_obj = SiteSettings.load()
        request = self.factory.post("/admin/cms/sitesettings/")

        with patch("apps.cms.admin.layout.site_settings.cache") as mock_cache:
            self.admin.save_model(request, settings_obj, form=None, change=True)
            mock_cache.delete.assert_called_once_with("layout:data")

    def test_has_add_permission_blocked_once_singleton_exists(self):
        request = self.factory.get("/admin/cms/sitesettings/")
        request.user = make_admin(email="cms-settings@example.com")
        self.assertTrue(self.admin.has_add_permission(request))
        SiteSettings.objects.create()
        self.assertFalse(self.admin.has_add_permission(request))

    def test_has_add_permission_denied_for_a_regular_member(self):
        """Even with no singleton yet, a member who is not an Admin cannot add SiteSettings."""
        request = self.factory.get("/admin/cms/sitesettings/")
        request.user = make_member(email="member-settings@example.com")
        self.assertFalse(self.admin.has_add_permission(request))

    def test_has_delete_permission_always_false(self):
        request = self.factory.get("/admin/cms/sitesettings/")
        self.assertFalse(self.admin.has_delete_permission(request))
