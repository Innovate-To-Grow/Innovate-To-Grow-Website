import http.client
import json
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from apps.cms.services.news.url_guard import UnsafeUrlError
from apps.mcp_server.services.oauth import cimd
from apps.mcp_server.services.oauth.errors import UntrustedRequestError
from apps.mcp_server.tests.helpers import CLAUDE_CIMD


def _response(body: bytes, status: int = 200):
    response = MagicMock(status=status)
    response.__enter__.return_value = response
    response.read.side_effect = lambda size=-1: body[:size] if size >= 0 else body
    return response


class FetchDocumentTests(SimpleTestCase):
    def setUp(self):
        self.server = self.enterContext(patch.object(cimd, "GuardedHTTPSConnection"))
        self.connection = self.server.return_value

    def _fetch(self, response):
        self.connection.getresponse.return_value = response
        return cimd.fetch_document(*cimd.validate_client_id(CLAUDE_CIMD))

    def test_reads_json_from_the_selected_host_with_a_short_timeout_and_a_named_user_agent(self):
        result = self._fetch(_response(json.dumps({"a": 1}).encode()))
        self.assertEqual(result, {"a": 1})
        self.server.assert_called_once_with("claude.ai", 443, timeout=cimd.FETCH_TIMEOUT_SECONDS)
        self.connection.request.assert_called_once_with(
            "GET",
            "/oauth/mcp-oauth-client-metadata",
            headers={"Accept": "application/json", "User-Agent": cimd.USER_AGENT},
        )
        self.connection.close.assert_called_once_with()
        self.assertNotIn("Python-urllib", cimd.USER_AGENT)

    def test_redirect_is_refused_without_a_second_request_or_reading_the_body(self):
        response = _response(b"{}", status=302)
        response.headers = {"Location": "https://example.org/elsewhere"}
        with self.assertRaisesMessage(UntrustedRequestError, "redirected"):
            self._fetch(response)
        self.server.assert_called_once()
        self.connection.request.assert_called_once()
        response.read.assert_not_called()
        self.connection.close.assert_called_once_with()

    def test_error_status_cannot_supply_a_document(self):
        with self.assertRaisesMessage(UntrustedRequestError, "could not be fetched"):
            self._fetch(_response(b"{}", status=404))

    def test_oversized_document_is_refused(self):
        with self.assertRaisesMessage(UntrustedRequestError, "could not be fetched"):
            self._fetch(_response(b" " * (cimd.MAX_DOCUMENT_BYTES + 1)))

    def test_bad_json_is_refused(self):
        with self.assertRaises(UntrustedRequestError):
            self._fetch(_response(b"not json"))

    def test_network_failures_are_refused(self):
        for error in (
            http.client.BadStatusLine("bad"),
            OSError("down"),
            TimeoutError("slow"),
            UnsafeUrlError("private"),
        ):
            with self.subTest(error=error), self.assertRaises(UntrustedRequestError):
                self.connection.request.side_effect = error
                self._fetch(_response(b"{}"))
