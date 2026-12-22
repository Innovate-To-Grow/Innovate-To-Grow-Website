from django.conf import settings
from django.test import RequestFactory, SimpleTestCase
from django.urls import reverse

from apps.core.tests.admin.navigation.test_admin_index_navigation import _AdminIndexNavigationCase


class McpNavigationConfigTest(SimpleTestCase):
    def test_mcp_connections_entry_stays_active_on_its_four_pages(self):
        navigation = settings.UNFOLD["SIDEBAR"]["navigation"]
        site_settings = next(section for section in navigation if section["title"] == "Site Settings")
        entry = next(item for item in site_settings["items"] if item["title"] == "MCP Connections")
        factory = RequestFactory()

        for path in (
            "/admin/mcp_server/mcpconnection/",
            "/admin/mcp_server/mcpapproval/",
            "/admin/mcp_server/mcpapproval/1/change/",
            "/admin/mcp_server/mcpcalllog/",
            "/admin/mcp_server/mcpcalllog/1/change/",
            "/admin/mcp_server/connect/",
        ):
            self.assertTrue(entry["active"](factory.get(path)), path)
        self.assertFalse(entry["active"](factory.get("/admin/core/request-limits/")))

    def test_mcp_pages_are_grouped_under_one_tab_group(self):
        tabs = settings.UNFOLD["TABS"]
        model_tab = next(tab for tab in tabs if "mcp_server.mcpconnection" in tab.get("models", []))
        page_tab = next(tab for tab in tabs if tab.get("page") == "mcp_server_connect")
        expected = [
            {"title": "Connections", "link": "/admin/mcp_server/mcpconnection/"},
            {"title": "Approvals", "link": "/admin/mcp_server/mcpapproval/"},
            {"title": "Call log", "link": "/admin/mcp_server/mcpcalllog/"},
            {"title": "Connect a client", "link": "/admin/mcp_server/connect/"},
        ]

        self.assertEqual(
            model_tab["models"], ["mcp_server.mcpconnection", "mcp_server.mcpapproval", "mcp_server.mcpcalllog"]
        )
        self.assertEqual(model_tab["items"], expected)
        self.assertEqual(page_tab["items"], expected)


class McpAdminNavigationTest(_AdminIndexNavigationCase):
    def test_mcp_pages_render_as_admin_tabs(self):
        for url in (
            reverse("admin:mcp_server_mcpconnection_changelist"),
            reverse("admin:mcp_server_mcpapproval_changelist"),
            reverse("admin:mcp_server_mcpcalllog_changelist"),
            reverse("admin:mcp_server_connect"),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'id="tabs-items"')
                self.assertContains(response, f'href="{url}" class="active"')
                self.assertContains(response, "MCP Connections")
