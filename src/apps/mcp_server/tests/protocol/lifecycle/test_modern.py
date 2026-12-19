"""2026-07-28 (stateless) requests: discovery, ``resultType``, cache hints and HTTP status for unknown methods."""

from django.core.cache import cache
from django.test import TestCase

from apps.mcp_server.services.protocol import jsonrpc
from apps.mcp_server.services.protocol.dispatch import LIST_TTL_MS
from apps.mcp_server.services.protocol.versions import PROTOCOL_META_KEY, SUPPORTED
from apps.mcp_server.tests.helpers import McpTestClient, make_admin, make_connection, make_token
from apps.mcp_server.tests.protocol.runner.tools import registered

MODERN = "2026-07-28"


class ModernRequestTests(TestCase):
    def setUp(self):
        cache.clear()
        self.token = make_token(make_connection(make_admin()))
        self.mcp = McpTestClient(self.token, version=MODERN)

    def test_server_discover_lists_versions_and_cache_hints(self):
        result = self.mcp.post("server/discover", headers={"Mcp-Method": "server/discover"}).json()["result"]

        self.assertEqual(result["supportedVersions"], list(SUPPORTED))
        self.assertEqual(result["serverInfo"]["name"], "i2g-admin")
        self.assertEqual((result["ttlMs"], result["cacheScope"]), (LIST_TTL_MS, "private"))
        self.assertEqual(result["resultType"], "complete")
        self.assertIn("I2G Admin", result["instructions"])

    def test_every_modern_result_says_it_is_complete(self):
        self.assertEqual(self.mcp.post("ping").json()["result"], {"resultType": "complete"})
        with registered():
            call = self.mcp.post("tools/call", {"name": "echo", "arguments": {}}).json()["result"]
            listed = self.mcp.post("tools/list").json()["result"]
        self.assertEqual(call["resultType"], "complete")
        self.assertEqual(
            (listed["resultType"], listed["ttlMs"], listed["cacheScope"]), ("complete", LIST_TTL_MS, "private")
        )

    def test_the_version_can_come_from_meta_instead_of_the_header(self):
        legacy_header = McpTestClient(self.token, version="")
        params = {"_meta": {PROTOCOL_META_KEY: MODERN}}

        self.assertEqual(legacy_header.post("ping", params).json()["result"], {"resultType": "complete"})

    def test_an_unknown_method_is_a_404(self):
        response = self.mcp.post("resources/list")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["code"], jsonrpc.METHOD_NOT_FOUND)

    def test_a_2025_client_gets_200_for_an_unknown_method_and_no_cache_hints(self):
        legacy = McpTestClient(self.token)
        response = legacy.post("resources/list")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["error"]["code"], jsonrpc.METHOD_NOT_FOUND)

        with registered():
            listed = legacy.post("tools/list").json()["result"]
        self.assertEqual(set(listed), {"tools"})
