from django.core.exceptions import PermissionDenied
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from apps.mcp_server.admin.urls import connect_view, patch_admin_urls
from apps.mcp_server.tests.helpers import make_admin

URL = reverse("admin:mcp_server_connect")
MCP_URL = "https://api.example.edu/mcp"


@override_settings(BACKEND_URL="https://api.example.edu")
class ConnectPageTest(TestCase):
    def test_the_page_shows_the_url_and_every_client(self):
        self.client.force_login(make_admin())

        response = self.client.get(URL)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<code id="mcp-url"')
        self.assertContains(response, MCP_URL)
        for text in (
            "Add custom connector",
            "Add custom MCP server",
            f"codex mcp add i2g-admin --url {MCP_URL}",
            "[mcp_servers.i2g-admin]",
            f"claude mcp add --transport http i2g-admin {MCP_URL}",
            "&quot;mcpServers&quot;",
            "mcp_server/copy.js",
            'data-copy-target="mcp-url"',
            "30 days",
        ):
            self.assertContains(response, text)
        self.assertNotContains(response, "onclick")

    def test_a_signed_out_visitor_is_sent_to_sign_in(self):
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 302)

    def test_the_view_refuses_a_non_admin(self):
        request = RequestFactory().get(URL)
        request.user = make_admin("x@example.com")
        request.user.is_staff = False
        with self.assertRaises(PermissionDenied):
            connect_view(request)

    def test_patching_twice_is_harmless(self):
        patch_admin_urls()
        self.assertEqual(reverse("admin:mcp_server_connect"), "/admin/mcp_server/connect/")
