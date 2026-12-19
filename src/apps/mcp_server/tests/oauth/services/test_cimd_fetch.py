import json
import urllib.error
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from apps.cms.services.news.url_guard import UnsafeUrlError
from apps.mcp_server.services.oauth import cimd
from apps.mcp_server.services.oauth.errors import UntrustedRequestError
from apps.mcp_server.tests.helpers import CLAUDE_CIMD


def _response(body: bytes, url: str = CLAUDE_CIMD):
    response = MagicMock()
    response.__enter__.return_value = response
    response.geturl.return_value = url
    response.read.side_effect = lambda size=-1: body[:size] if size >= 0 else body
    return response


class FetchDocumentTests(SimpleTestCase):
    def _fetch(self, **kwargs):
        with patch.object(cimd, "safe_urlopen", **kwargs) as opener:
            result = cimd.fetch_document(CLAUDE_CIMD)
        return result, opener

    def test_reads_json_with_a_short_timeout_and_a_named_user_agent(self):
        result, opener = self._fetch(return_value=_response(json.dumps({"a": 1}).encode()))
        self.assertEqual(result, {"a": 1})
        opener.assert_called_once_with(
            CLAUDE_CIMD,
            timeout=cimd.FETCH_TIMEOUT_SECONDS,
            headers={"Accept": "application/json", "User-Agent": cimd.USER_AGENT},
        )
        # claude.ai's bot filter answers 403 to urllib's default "Python-urllib/x.y" agent.
        self.assertNotIn("Python-urllib", cimd.USER_AGENT)

    def test_a_redirect_is_refused(self):
        with self.assertRaisesMessage(UntrustedRequestError, "redirected"):
            self._fetch(return_value=_response(b"{}", url="https://claude.ai/elsewhere"))

    def test_oversized_document_is_refused(self):
        with self.assertRaisesMessage(UntrustedRequestError, "could not be fetched"):
            self._fetch(return_value=_response(b" " * (cimd.MAX_DOCUMENT_BYTES + 1)))

    def test_bad_json_is_refused(self):
        with self.assertRaises(UntrustedRequestError):
            self._fetch(return_value=_response(b"not json"))

    def test_network_failures_are_refused(self):
        for error in (
            urllib.error.HTTPError(CLAUDE_CIMD, 404, "Not Found", {}, None),
            urllib.error.URLError("down"),
            TimeoutError("slow"),
            UnsafeUrlError("private"),
        ):
            with self.subTest(error=error), self.assertRaises(UntrustedRequestError):
                self._fetch(side_effect=error)
