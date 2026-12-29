import json

from django.contrib.contenttypes.models import ContentType
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.authn.models import ContactEmail
from apps.cms.models import CMSPage, SiteSettings
from apps.cms.tests.cms.import_export.test_cms_import_export_extra import Member


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
class CMSPageAdminViewMethodTests(TestCase):
    def setUp(self):
        self.staff = Member.objects.create_superuser(password="testpass123", first_name="View", last_name="Admin")
        ContactEmail.objects.create(
            member=self.staff, email_address="view-admin@example.com", email_type="primary", verified=True
        )
        self.client.login(username="view-admin@example.com", password="testpass123")

    def test_add_view_injects_editor_context(self):
        response = self.client.get(reverse("admin:cms_cmspage_add"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "CMS_ROUTE_EDITOR")

    def test_save_related_persists_blocks_from_json(self):
        # Posting the add form with blocks_json drives save_related -> save_blocks_from_json.
        blocks_json = json.dumps(
            [{"block_type": "rich_text", "admin_label": "Body", "data": {"body_html": "<p>Hi</p>"}}]
        )
        response = self.client.post(
            reverse("admin:cms_cmspage_add"),
            {
                "slug": "save-related-page",
                "route": "/save-related-page",
                "title": "Save Related",
                "meta_description": "",
                "page_css_class": "",
                "status": "draft",
                "sort_order": 0,
                "published_at": "",
                "blocks_json": blocks_json,
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        page = CMSPage.objects.get(slug="save-related-page")
        self.assertEqual(page.blocks.count(), 1)
        self.assertEqual(page.blocks.first().block_type, "rich_text")

    @override_settings(FRONTEND_URL="https://site.example.invalid")
    def test_root_shortcut_tracks_the_published_homepage(self):
        root = CMSPage.objects.create(title="Default", slug="root", route="/", status="published")
        selected = CMSPage.objects.create(title="Welcome", slug="welcome", route="/welcome", status="published")
        shortcut = reverse("admin:view_on_site", args=[ContentType.objects.get_for_model(CMSPage).pk, root.pk])
        settings = SiteSettings.load()
        settings.homepage_page = selected
        settings.save()
        self.assertNotContains(self.client.get(reverse("admin:cms_cmspage_change", args=[root.pk])), shortcut)
        self.assertEqual(self.client.get(shortcut).status_code, 404)
        self.assertEqual(selected.public_site_url(), "https://site.example.invalid/welcome")

        selected.status = "draft"
        selected.save(update_fields=["status"])
        self.assertRedirects(self.client.get(shortcut), "https://site.example.invalid/", fetch_redirect_response=False)
        settings.homepage_page = root
        settings.save()
        self.assertEqual(root.public_site_url(), "https://site.example.invalid/")

    @override_settings(FRONTEND_URL="https://site.example.invalid")
    def test_view_on_site_redirect_requires_sign_in_and_published_page(self):
        page = CMSPage.objects.create(title="Public page", slug="public", route="/public", status="published")
        shortcut = reverse("admin:view_on_site", args=[ContentType.objects.get_for_model(CMSPage).pk, page.pk])
        form = self.client.get(reverse("admin:cms_cmspage_change", args=[page.pk]))
        self.assertContains(form, shortcut)
        self.assertRedirects(
            self.client.get(shortcut), "https://site.example.invalid/public", fetch_redirect_response=False
        )

        page.status = "draft"
        page.save(update_fields=["status"])
        form = self.client.get(reverse("admin:cms_cmspage_change", args=[page.pk]))
        self.assertNotContains(form, shortcut)
        self.assertEqual(self.client.get(shortcut).status_code, 404)

        self.client.logout()
        self.assertIn("/admin/login/", self.client.get(shortcut).headers["Location"])
