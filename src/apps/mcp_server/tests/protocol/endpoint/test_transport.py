"""Streamable HTTP framing at /mcp: Origin checks, methods, JSON-RPC envelopes, notifications and header checks."""

import json
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings

from apps.mcp_server.models import McpConnection
from apps.mcp_server.services.protocol import jsonrpc
from apps.mcp_server.services.protocol.versions import SUPPORTED
from apps.mcp_server.tests.helpers import McpTestClient, make_admin, make_connection, make_token


class TransportTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.token = make_token(make_connection(make_admin()))
        self.mcp = McpTestClient(self.token)

    def raw(self, body, **extra):
        headers = {"HTTP_AUTHORIZATION": f"Bearer {self.token}", **extra}
        return self.client.post("/mcp", data=body, content_type="application/json", **headers)


@override_settings(BACKEND_URL="https://api.example.edu", MCP_EXTRA_ALLOWED_ORIGINS=("https://tools.example",))
class OriginTests(TransportTestCase):
    def test_a_foreign_origin_is_refused_before_authentication(self):
        response = self.client.post("/mcp", data="{}", content_type="application/json", HTTP_ORIGIN="https://evil.x")

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"]["code"], jsonrpc.INVALID_REQUEST)
        self.assertNotIn("WWW-Authenticate", response)

    def test_known_origins_pass(self):
        for origin in ("https://claude.ai", "https://chatgpt.com/", "https://api.example.edu", "https://tools.example"):
            with self.subTest(origin=origin):
                connection = make_connection(make_admin(email=f"{len(origin)}@example.com"))
                response = McpTestClient(make_token(connection)).post("ping", headers={"Origin": origin})
                self.assertEqual(response.status_code, 200)


class MethodTests(TransportTestCase):
    def test_get_and_delete_are_not_allowed(self):
        for method in (self.client.get, self.client.delete):
            response = method("/mcp")
            self.assertEqual(response.status_code, 405)
            self.assertEqual(response["Allow"], "POST")


class EnvelopeTests(TransportTestCase):
    def assert_rpc_error(self, response, code, status=200, message_id=None):
        self.assertEqual(response.status_code, status)
        body = response.json()
        self.assertEqual((body["error"]["code"], body["id"]), (code, message_id))
        return body

    def test_invalid_json_is_a_parse_error(self):
        self.assert_rpc_error(self.raw("{nope"), jsonrpc.PARSE_ERROR, 400)
        self.assert_rpc_error(self.raw(b"\xff\xfe"), jsonrpc.PARSE_ERROR, 400)

    def test_a_batch_an_empty_body_or_a_non_2_0_message_is_an_invalid_request(self):
        batch = json.dumps([{"jsonrpc": "2.0", "id": 1, "method": "ping"}])
        self.assert_rpc_error(self.raw(batch), jsonrpc.INVALID_REQUEST)
        self.assert_rpc_error(self.raw(""), jsonrpc.INVALID_REQUEST)
        self.assert_rpc_error(self.raw(json.dumps({"jsonrpc": "1.0", "id": 4, "method": "ping"})), -32600, 200, 4)
        self.assert_rpc_error(self.raw(json.dumps({"jsonrpc": "2.0", "id": 5})), jsonrpc.INVALID_REQUEST, 200, 5)

    def test_params_must_be_an_object(self):
        body = json.dumps({"jsonrpc": "2.0", "id": 6, "method": "ping", "params": [1]})
        self.assert_rpc_error(self.raw(body), jsonrpc.INVALID_PARAMS, 200, 6)

    def test_a_too_large_body_is_refused(self):
        with patch("apps.mcp_server.views.endpoint.MAX_BODY_BYTES", 10):
            self.assert_rpc_error(self.raw(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"})), -32600, 413)

    def test_a_notification_is_accepted_without_a_body(self):
        response = self.mcp.post("notifications/initialized", notification=True)

        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.content, b"")

    def test_mcp_method_must_match_the_body(self):
        response = self.mcp.post("ping", headers={"Mcp-Method": "tools/list"})
        self.assert_rpc_error(response, jsonrpc.HEADER_MISMATCH, 400, 1)

        self.assertEqual(self.mcp.post("ping", headers={"Mcp-Method": "ping"}).status_code, 200)

    def test_an_rpc_error_keeps_the_request_id(self):
        body = self.assert_rpc_error(self.mcp.post("nope/nope"), jsonrpc.METHOD_NOT_FOUND, 200, 1)

        self.assertEqual(body["error"]["message"], "Method not found: nope/nope")
        self.assertNotIn("data", body["error"])

    def test_an_unsupported_protocol_version_is_a_400_listing_the_supported_ones(self):
        future = McpTestClient(self.token, version="2099-01-01")
        for kwargs in ({}, {"notification": True}):
            with self.subTest(**kwargs):
                response = future.post("notifications/initialized" if kwargs else "ping", **kwargs)
                body = response.json()
                self.assertEqual((response.status_code, body["error"]["code"]), (400, jsonrpc.UNSUPPORTED_VERSION))
                self.assertEqual(body["error"]["data"], {"supported": list(SUPPORTED)})

    def test_initialize_and_a_missing_version_header_are_still_served(self):
        initialize = {"protocolVersion": "2099-01-01", "capabilities": {}, "clientInfo": {"name": "x"}}
        self.assertEqual(
            McpTestClient(self.token, version="2099-01-01").post("initialize", initialize).status_code, 200
        )
        self.assertEqual(self.raw(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"})).status_code, 200)


class LastUsedTests(TransportTestCase):
    def test_any_authenticated_request_records_use_without_initialize(self):
        connection = McpConnection.objects.get()
        self.assertIsNone(connection.last_used_at)

        self.assertEqual(McpTestClient(self.token, version="2026-07-28").post("tools/list").status_code, 200)

        connection.refresh_from_db()
        self.assertIsNotNone(connection.last_used_at)
        self.assertEqual(connection.last_client_info, {})
