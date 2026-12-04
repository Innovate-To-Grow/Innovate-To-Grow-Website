"""The sitemap lists the site root when the homepage is a selected page with a route of its own."""

from xml.etree import ElementTree

from django.core.cache import cache
from django.test import TestCase
from django.test.utils import override_settings
from rest_framework.test import APIClient

from apps.cms.models import CMSPage, SiteSettings

NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
BASE = "https://frontend.example.org"


@override_settings(FRONTEND_URL=BASE)
class SitemapHomepageRootTests(TestCase):
    def setUp(self):
        cache.clear()
        CMSPage.objects.filter(route="/").delete()
        self.home = CMSPage.objects.create(slug="home", route="/home", title="Home", status="published")

    def _select_homepage(self, page):
        settings = SiteSettings.load()
        settings.homepage_page = page
        settings.save()

    def _entries(self):
        response = APIClient().get("/sitemap.xml")
        self.assertEqual(response.status_code, 200)
        urls = ElementTree.fromstring(response.content).iter(f"{NS}url")
        return [(url.findtext(f"{NS}loc"), url.findtext(f"{NS}lastmod")) for url in urls]

    def test_selected_homepage_lists_the_site_root(self):
        self._select_homepage(self.home)
        entries = dict(self._entries())
        self.assertIn(f"{BASE}/", entries)
        self.assertEqual(entries[f"{BASE}/"], entries[f"{BASE}/home"])

    def test_root_is_not_listed_without_a_published_homepage(self):
        self.assertNotIn(f"{BASE}/", dict(self._entries()))
        self.home.status = "draft"
        self.home.save()
        self._select_homepage(self.home)
        self.assertNotIn(f"{BASE}/", dict(self._entries()))

    def test_a_published_root_page_is_listed_once(self):
        CMSPage.objects.create(slug="root", route="/", title="Root", status="published")
        self._select_homepage(self.home)
        locs = [loc for loc, _lastmod in self._entries()]
        self.assertEqual(locs.count(f"{BASE}/"), 1)
