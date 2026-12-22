"""D-4: /mcp takes a body over ``MAX_BODY_BYTES`` only for a cms_upload_asset call, up to the upload cap as base64. The
view reads the stream itself (``request.body`` stops at ``DATA_UPLOAD_MAX_MEMORY_SIZE``) and never past that limit."""

import base64
import json
from unittest.mock import patch

from django.test import override_settings

from apps.cms.models import CMSAsset
from apps.mcp_server.models import McpConnection
from apps.mcp_server.services.protocol import jsonrpc
from apps.mcp_server.services.tools.content.assets import max_upload_body_bytes

from ...helpers import decide
from .test_transport import TransportTestCase

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 6_000  # about 8,000 characters as base64


def call(name: str, arguments: dict) -> str:
    params = {"name": name, "arguments": arguments}
    return json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params})


def upload(content: bytes = PNG) -> str:
    return call("cms_upload_asset", {"filename": "logo.png", "content_base64": base64.b64encode(content).decode()})


# Small limits, so a few kilobytes stand for megabytes: request.body would refuse every body below.
@override_settings(DATA_UPLOAD_MAX_MEMORY_SIZE=1_000)
@patch("apps.mcp_server.views.endpoint.MAX_BODY_BYTES", 2_000)
@override_settings(STORAGES={"default": {"BACKEND": "django.core.files.storage.InMemoryStorage"}})
class UploadBodyTests(TransportTestCase):
    def assert_too_large(self, response):
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.json()["error"]["code"], jsonrpc.INVALID_REQUEST)

    def test_an_upload_may_send_more_than_any_other_call(self):
        response = self.raw(upload())

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["result"]["isError"], response.json())
        self.assertFalse(CMSAsset.objects.exists())
        decide(response.json()["result"]["structuredContent"], McpConnection.objects.get().owner)
        self.assertFalse(self.raw(upload()).json()["result"]["isError"])
        self.assertEqual(CMSAsset.objects.get().file.size, len(PNG))

    def test_any_other_call_of_that_size_is_refused(self):
        ping = {"jsonrpc": "2.0", "id": 2, "method": "ping", "params": {"padding": "y" * 3_000}}

        self.assert_too_large(self.raw(call("cms_get_page", {"slug": "x" * 8_000})))
        self.assert_too_large(self.raw(json.dumps(ping)))

    def test_a_body_over_the_upload_limit_is_refused_unread(self):
        with patch("apps.mcp_server.views.endpoint.max_upload_body_bytes", return_value=5_000):
            self.assert_too_large(self.raw(upload()))
            self.assert_too_large(self.raw(upload(b"\x89PNG"), CONTENT_LENGTH="6000"))

        self.assertFalse(CMSAsset.objects.exists())

    def test_a_malformed_content_length_is_read_as_no_body(self):
        response = self.raw(upload(), CONTENT_LENGTH="many")  # the server reads nothing, so there is no message

        self.assertEqual(response.json()["error"]["code"], jsonrpc.INVALID_REQUEST)
        self.assertFalse(CMSAsset.objects.exists())

    def test_the_upload_limit_is_the_cap_as_base64_plus_room_for_the_call(self):
        with override_settings(MCP_ASSET_UPLOAD_MAX_BYTES=3_000):
            self.assertEqual(max_upload_body_bytes(), 4_000 + 64 * 1024)
