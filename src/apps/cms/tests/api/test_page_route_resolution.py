"""Public page resolution: malformed routes 404 without lookups, redirects are cached, homepage fallback."""

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.cms.models import CMSPage, RouteRedirect, SiteSettings


class PageRouteResolutionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.target = CMSPage.objects.create(slug="target", route="/target", title="Target", status="published")

    def test_protocol_relative_route_is_not_found(self):
        response = self.client.get("/cms/pages//evil.example/")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.data, {"detail": "Page not found."})

    def test_routes_invalid_for_both_legacy_and_cms_rules_are_not_found(self):
        for path in ("/cms/pages/a%5Cb/", "/cms/pages/%2e%2e/", "/cms/pages/bad%ZZ/", "/cms/pages/a%20b/"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.data, {"detail": "Page not found."})

    def test_redirect_is_cached_until_invalidated(self):
        RouteRedirect.objects.create(source_path="/old-target", destination_path="/target", is_active=True)
        expected = {"redirect_to": "/target", "permanent": True}
        self.assertEqual(self.client.get("/cms/pages/old-target/").data, expected)
        self.assertEqual(cache.get("cms:page:/old-target"), expected)
        with self.assertNumQueries(0):
            self.assertEqual(self.client.get("/cms/pages/old-target/").data, expected)

    def test_draft_page_is_hidden_from_the_public(self):
        CMSPage.objects.create(slug="draft", route="/draft", title="Draft", status="draft")
        self.assertEqual(self.client.get("/cms/pages/draft/").status_code, 404)
        self.assertEqual(self.client.get("/cms/pages/draft/?preview=true").status_code, 404)
        self.assertIsNone(cache.get("cms:page:/draft"))


class HomepageResolutionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        CMSPage.objects.filter(route="/").delete()

    def test_no_selected_or_root_page_is_not_found_and_not_cached(self):
        response = self.client.get("/cms/homepage/")
        self.assertEqual(response.status_code, 404)
        self.assertIsNone(cache.get("cms:homepage"))

    def test_unpublished_selected_homepage_falls_back_to_the_root_page(self):
        draft = CMSPage.objects.create(slug="draft-home", route="/draft-home", title="Draft", status="draft")
        CMSPage.objects.create(slug="root", route="/", title="Root", status="published")
        settings = SiteSettings.load()
        settings.homepage_page = draft
        settings.save()
        response = self.client.get("/cms/homepage/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["title"], "Root")
