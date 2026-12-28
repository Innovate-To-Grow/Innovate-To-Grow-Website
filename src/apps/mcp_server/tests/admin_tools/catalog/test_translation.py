"""The MCP translation catalog uses the signed-in Admin view."""

from django.urls import reverse

from ..support import AdminToolTestCase


class AdminTranslationTests(AdminToolTestCase):
    def test_catalog_matches_admin_javascript(self):
        self.client.force_login(self.admin)
        browser = self.client.get(reverse("admin:jsi18n"))
        self.assertEqual(browser.status_code, 200)
        actual = self.ok("get_admin_javascript_catalog", {})
        self.assertEqual(actual["content_type"], browser["Content-Type"])
        self.assertEqual(actual["javascript"], browser.content.decode(browser.charset))
