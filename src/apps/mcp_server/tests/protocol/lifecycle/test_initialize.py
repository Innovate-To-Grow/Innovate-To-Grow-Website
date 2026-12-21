"""``initialize`` and ``ping`` for 2025-revision clients: version negotiation, server identity and client info."""

from django.core.cache import cache
from django.test import TestCase

from apps.mcp_server.services.protocol.instructions import INSTRUCTIONS
from apps.mcp_server.services.protocol.versions import LEGACY
from apps.mcp_server.tests.helpers import McpTestClient, make_admin, make_connection, make_token


class InitializeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.connection = make_connection(make_admin())
        self.mcp = McpTestClient(make_token(self.connection))

    def initialize(self, **params):
        response = self.mcp.post("initialize", params)
        self.assertEqual(response.status_code, 200)
        return response.json()["result"]

    def test_each_2025_revision_is_answered_with_itself(self):
        for version in LEGACY:
            with self.subTest(version=version):
                self.assertEqual(self.initialize(protocolVersion=version)["protocolVersion"], version)

    def test_an_unknown_missing_or_2026_revision_gets_the_latest_2025_one(self):
        for version in ("1999-01-01", None, "2026-07-28"):
            with self.subTest(version=version):
                self.assertEqual(self.initialize(protocolVersion=version)["protocolVersion"], "2025-11-25")

    def test_the_server_describes_itself(self):
        result = self.initialize(protocolVersion="2025-06-18")

        # 1.2.0: the release docs/operations/mcp-server.md describes (the sheet sync and job tools).
        self.assertEqual(result["serverInfo"], {"name": "i2g-admin", "title": "I2G Admin", "version": "1.2.0"})
        self.assertEqual(result["capabilities"], {"tools": {"listChanged": False}})
        self.assertEqual(result["instructions"], INSTRUCTIONS)
        # Custom admin pages are out of reach, and describe_model says where to go instead (F-20).
        self.assertIn("No tool reaches I2G Admin's custom pages", result["instructions"])
        self.assertIn("unavailable_actions", result["instructions"])
        self.assertNotIn("resultType", result)

    def test_client_info_is_stored_on_the_connection_trimmed(self):
        info = {"name": "claude-ai", "title": "Claude", "version": "x" * 150, "extra": "dropped"}

        self.initialize(protocolVersion="2025-11-25", clientInfo=info)

        self.connection.refresh_from_db()
        self.assertEqual(
            self.connection.last_client_info, {"name": "claude-ai", "title": "Claude", "version": "x" * 100}
        )
        self.assertIsNotNone(self.connection.last_used_at)

    def test_client_info_that_is_not_an_object_is_ignored(self):
        self.initialize(protocolVersion="2025-11-25", clientInfo="claude")

        self.connection.refresh_from_db()
        self.assertEqual(self.connection.last_client_info, {})

    def test_ping_answers_an_empty_result(self):
        self.assertEqual(self.mcp.post("ping").json()["result"], {})
