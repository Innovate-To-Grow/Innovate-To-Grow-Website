from bs4 import BeautifulSoup
from django.test import TestCase
from django.urls import reverse

from apps.authn.models import ContactEmail
from apps.mcp_server.models import McpConnection
from apps.mcp_server.services.tools import all_tools
from apps.mcp_server.tests.helpers import make_admin
from apps.mcp_server.tests.oauth.support import make_request

from .test_consent import APPROVE


class ConsentInterfaceTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.authorization = make_request()
        self.url = reverse("mcp_server:consent", args=[self.authorization.pk])
        self.client.force_login(self.admin)

    def test_approval_identifies_the_signed_in_account_and_client(self):
        owner = make_admin(email="owner@example.org")
        ContactEmail.objects.create(member=owner, email_address="owner@example.org", email_type="primary")
        self.client.force_login(owner)
        page = BeautifulSoup(self.client.get(self.url).content, "html.parser")
        approve = page.select_one('button[value="approve"]')
        warning = page.find(id=approve["aria-describedby"])
        self.assertEqual(warning.select_one(".account").get_text(strip=True), owner.get_primary_email())
        self.assertIn(self.authorization.client_name, warning.get_text())
        self.assertNotIn(str(self.admin), warning.get_text())

    def test_account_warning_without_a_primary_email(self):
        response = self.client.get(self.url)
        self.assertContains(response, "No name or primary email")
        self.assertNotContains(response, str(self.admin.pk))
        self.admin.first_name = "Morgan"
        self.admin.save(update_fields=["first_name"])
        self.assertContains(self.client.get(self.url), '<bdi class="account">Morgan</bdi>')

    def test_tool_preview_matches_discovery_for_every_grant(self):
        page = BeautifulSoup(self.client.get(self.url).content, "html.parser")
        for level, delivery, sheets in (
            ("read", False, False),
            ("write", False, False),
            ("full", False, False),
            ("full", True, False),
            ("full", False, True),
            ("full", True, True),
        ):
            with self.subTest(level=level, delivery=delivery, sheets=sheets):
                grant = McpConnection(access_level=level, allow_delivery=delivery, allow_sheet_sync=sheets)
                expected = [tool.title for tool in all_tools() if tool.available_to(grant)]
                shown = [
                    item.get_text(strip=True)
                    for item in page.select(".tool-list li")
                    if grant.allows(item["data-access"])
                    and (delivery or not item.has_attr("data-delivery"))
                    and (sheets or not item.has_attr("data-sheets"))
                ]
                self.assertCountEqual(shown, expected)

    def test_rendered_access_choices_default_to_read_only(self):
        page = BeautifulSoup(self.client.get(self.url).content, "html.parser")
        choices = page.select('input[type="radio"][name="access_level"]')
        self.assertEqual([choice["value"] for choice in choices], McpConnection.AccessLevel.values)
        self.assertEqual([choice["value"] for choice in choices if choice.has_attr("checked")], ["read"])
        for choice in choices:
            for attribute in ("aria-labelledby", "aria-describedby"):
                self.assertTrue(page.find(id=choice[attribute]).get_text(strip=True))
        self.assertEqual(page.select_one('select[name="duration"] option[selected]')["value"], "24h")
        self.assertFalse(page.select('input[type="checkbox"][checked]'))

    def test_invalid_opt_in_preserves_the_selected_access_and_explains_the_error(self):
        response = self.client.post(self.url, {**APPROVE, "access_level": "write", "allow_sheet_sync": "on"})
        self.assertEqual(response.status_code, 400)
        page = BeautifulSoup(response.content, "html.parser")
        self.assertEqual([item["value"] for item in page.select('input[name="access_level"][checked]')], ["write"])
        option = page.select_one('input[name="allow_sheet_sync"][checked]')
        self.assertEqual(option["aria-invalid"], "true")
        self.assertIn("Choose full access", page.find(id=option["aria-describedby"]).get_text())
        self.assertFalse(McpConnection.objects.exists())
