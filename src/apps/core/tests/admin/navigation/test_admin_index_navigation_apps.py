"""The retired CLI Admin leaves no trace in the admin: no sidebar section, no tab group and no reachable pages."""

from django.conf import settings
from django.test import SimpleTestCase
from django.urls import reverse

from apps.core.tests.admin.navigation.test_admin_index_navigation import _AdminIndexNavigationCase

RETIRED_CLI_ADMIN_PATHS = (
    "/admin/cli_admin/",
    "/admin/cli_admin/cliaccesstoken/",
    "/admin/cli_admin/cliauthorizationcode/",
    "/admin/cli_admin/cliauditlog/",
)


def _mentions_cli_admin(value) -> bool:
    text = str(value).lower()
    return "cli_admin" in text or "cli admin" in text


class CliAdminNavigationConfigTest(SimpleTestCase):
    def test_no_sidebar_section_or_item_references_cli_admin(self):
        for section in settings.UNFOLD["SIDEBAR"]["navigation"]:
            with self.subTest(section=section["title"]):
                self.assertFalse(_mentions_cli_admin(section["title"]))
                for item in section["items"]:
                    self.assertFalse(_mentions_cli_admin(item["title"]), item)
                    self.assertFalse(_mentions_cli_admin(item["link"]), item)

    def test_no_tab_group_references_cli_admin(self):
        for tab in settings.UNFOLD["TABS"]:
            models = [model if isinstance(model, str) else model["name"] for model in tab.get("models", [])]
            with self.subTest(tab=tab.get("page") or models):
                self.assertFalse(any(_mentions_cli_admin(model) for model in models), models)
                for item in tab["items"]:
                    self.assertFalse(_mentions_cli_admin(item["title"]), item)
                    self.assertFalse(_mentions_cli_admin(item["link"]), item)


class CliAdminRemovedFromAdminTest(_AdminIndexNavigationCase):
    def test_admin_index_and_sidebar_have_no_cli_admin_link(self):
        for url in (reverse("admin:index"), reverse("admin:authn_member_changelist")):
            with self.subTest(url=url):
                response = self.client.get(url)

                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, "/admin/cli_admin/")
                self.assertNotContains(response, "CLI Admin")
                self.assertNotContains(response, "CLI Access")

    def test_retired_cli_admin_pages_are_not_found(self):
        for path in RETIRED_CLI_ADMIN_PATHS:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)

    def test_regular_admin_changelist_still_renders(self):
        response = self.client.get(reverse("admin:authn_member_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="/admin/authn/member/"')

    def test_admin_login_page_still_renders(self):
        self.client.logout()

        response = self.client.get(reverse("admin:login"))

        self.assertEqual(response.status_code, 200)
