"""Header links: the 0034 seed, URL validation, the /layout/ payload, cache invalidation and the admin page."""

import importlib

from django.apps import apps as global_apps
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase
from rest_framework.test import APIClient

from apps.cms.models import HeaderLink
from config.settings.base.integrations.admin.tabs import TABS

migration = importlib.import_module("apps.cms.migrations.0034_header_links")
Member = get_user_model()


class HeaderLinkSeedTests(TestCase):
    def test_the_migration_seeded_the_links_the_header_used_to_hard_code(self):
        self.assertEqual(
            list(HeaderLink.objects.values_list("label", "url", "open_in_new_tab", "is_active")),
            [(label, url, True, True) for label, url in migration.INITIAL_LINKS],
        )

    def test_the_seed_leaves_existing_links_alone(self):
        HeaderLink.objects.exclude(label="Give").delete()
        migration.seed_header_links(global_apps, None)
        self.assertEqual(list(HeaderLink.objects.values_list("label", flat=True)), ["Give"])

    def test_the_seed_fills_an_empty_table(self):
        HeaderLink.objects.all().delete()
        migration.seed_header_links(global_apps, None)
        self.assertEqual(HeaderLink.objects.count(), len(migration.INITIAL_LINKS))


class HeaderLinkValidationTests(TestCase):
    def _clean(self, url):
        HeaderLink(label="Link", url=url).full_clean()

    def test_accepts_https_mailto_and_site_paths(self):
        for url in ("https://directory.example.edu/", "http://example.edu", "mailto:i2g@example.edu", "/about"):
            with self.subTest(url=url):
                self._clean(url)

    def test_refuses_script_relative_and_protocol_relative_urls(self):
        for url in ("javascript:alert(1)", "data:text/html,x", "about", "//evil.example", "/\\evil.example", ""):
            with self.subTest(url=url), self.assertRaises(ValidationError):
                self._clean(url)


class HeaderLinksLayoutTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        HeaderLink.objects.all().delete()

    def test_serves_active_links_in_order(self):
        HeaderLink.objects.create(label="Give", url="https://give.example.edu/", sort_order=30)
        HeaderLink.objects.create(label="Directory", url="https://dir.example.edu/", sort_order=10)
        HeaderLink.objects.create(label="Hidden", url="https://hidden.example.edu/", sort_order=20, is_active=False)
        HeaderLink.objects.create(label="About", url="/about", sort_order=20, open_in_new_tab=False)

        links = self.client.get("/layout/").data["header_links"]

        self.assertEqual(
            [(link["label"], link["url"], link["open_in_new_tab"]) for link in links],
            [
                ("Directory", "https://dir.example.edu/", True),
                ("About", "/about", False),
                ("Give", "https://give.example.edu/", True),
            ],
        )
        self.assertEqual(set(links[0]), {"id", "label", "url", "open_in_new_tab", "created_at", "updated_at"})

    def test_no_links_is_an_empty_list(self):
        self.assertEqual(self.client.get("/layout/").data["header_links"], [])

    def test_saving_and_deleting_a_link_refreshes_the_cached_layout(self):
        self.assertEqual(self.client.get("/layout/").data["header_links"], [])

        with self.captureOnCommitCallbacks(execute=True):
            link = HeaderLink.objects.create(label="Apply", url="https://apply.example.edu/")
        self.assertEqual([item["label"] for item in self.client.get("/layout/").data["header_links"]], ["Apply"])

        with self.captureOnCommitCallbacks(execute=True):
            link.delete()
        self.assertEqual(self.client.get("/layout/").data["header_links"], [])


class HeaderLinkAdminTests(TestCase):
    def setUp(self):
        self.admin = Member.objects.create_superuser(
            email="admin@example.com", password="pw-123456789", first_name="Ada", last_name="Admin"
        )
        self.client.force_login(self.admin)

    def test_list_and_change_pages_render(self):
        link = HeaderLink.objects.first()
        self.assertEqual(self.client.get("/admin/cms/headerlink/").status_code, 200)
        self.assertEqual(self.client.get(f"/admin/cms/headerlink/{link.pk}/change/").status_code, 200)

    def test_sits_in_the_content_management_tabs_beside_menus_and_footer(self):
        tab = next(group for group in TABS if "cms.footercontent" in group.get("models", []))
        self.assertIn("cms.headerlink", tab["models"])
        titles = [item["title"] for item in tab["items"]]
        self.assertEqual(
            titles[titles.index("Menus") : titles.index("Footer") + 1], ["Menus", "Header Links", "Footer"]
        )
