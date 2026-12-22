from unittest.mock import patch
from urllib.parse import urlsplit

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from apps.mcp_server.services.oauth import cimd
from apps.mcp_server.services.oauth.errors import UntrustedRequestError
from apps.mcp_server.tests.helpers import CLAUDE_CIMD
from apps.mcp_server.tests.oauth.support import CLAUDE_DOCUMENT, CODE_CIMD

# Copies of the vendors' live documents (fetched 2026-12-19), trimmed to the fields that matter here.
REAL_DOCUMENTS = (
    {
        "client_id": CLAUDE_CIMD,
        "client_name": "Claude",
        "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"],
        "token_endpoint_auth_method": "none",
    },
    {
        "client_id": CODE_CIMD,
        "client_name": "Claude Code",
        "redirect_uris": ["http://localhost/callback", "http://127.0.0.1/callback"],
        "application_type": "native",
        "token_endpoint_auth_method": "none",
    },
    {
        "client_id": "https://chatgpt.com/oauth/client.json",
        "client_name": "ChatGPT",
        "redirect_uris": ["https://chatgpt.com/connector_platform_oauth_redirect"],
        "token_endpoint_auth_method": "private_key_jwt",
    },
)


class ClientIdTests(SimpleTestCase):
    def test_known_client_ids_pass(self):
        for client_id in (
            CLAUDE_CIMD,
            "https://claude.ai/oauth/claude-code-client-metadata",
            "https://chatgpt.com/oauth/client.json",
            "https://chatgpt.com/oauth/abc123/client.json",
            "https://claude.ai:443/oauth/mcp-oauth-client-metadata",
        ):
            parts = urlsplit(client_id)
            self.assertEqual(cimd.validate_client_id(client_id), (parts.hostname, parts.path))

    def test_bad_client_ids_are_refused(self):
        for client_id in (
            "",
            "https://claude.ai/" + "a" * 500,
            "http://claude.ai/oauth/x",
            "https://claude.ai/oauth/x#frag",
            "https://user:pw@claude.ai/oauth/x",
            "https://claude.ai:8443/oauth/x",
            "https://claude.ai:bad/oauth/x",
            "https://evil.example/oauth/x",
            "https://claude.ai.evil.example/x",
            "https://claude.ai/",
            "https://claude.ai",
            "https://claude.ai/oauth/../x",
            "https://claude.ai/./x",
            "https://claude.ai/oauth/x?next=1",
            "https://claude.ai/oauth/x?",
            "https://claude.ai/oauth/%2e%2e/x",
            "https://claude.ai/oauth/a%2Fb",
            "https://claude.ai//example.com/client.json",
            "https://claude.ai/oauth/\\client.json",
            "https://claude.ai/oauth/cli\nent.json",
            "https://[invalid/client.json",
            "https://@claude.ai/client.json",
        ):
            with self.subTest(client_id=client_id), self.assertRaises(UntrustedRequestError):
                cimd.validate_client_id(client_id)

    @override_settings(MCP_OAUTH_CLIENT_HOSTS=["Example.com"])
    def test_host_allowlist_is_overridable(self):
        self.assertEqual(cimd.client_hosts(), frozenset({"example.com"}))
        self.assertTrue(cimd.validate_client_id("https://example.com/client.json"))
        with self.assertRaises(UntrustedRequestError):
            cimd.validate_client_id(CLAUDE_CIMD)


class ParseDocumentTests(SimpleTestCase):
    def test_good_document(self):
        record = cimd.parse_document(CLAUDE_CIMD, CLAUDE_DOCUMENT)
        self.assertEqual(record["name"], "Claude")
        self.assertEqual(record["redirect_uris"], CLAUDE_DOCUMENT["redirect_uris"])

    def test_name_falls_back_to_the_host_and_is_trimmed(self):
        uris = ["https://claude.ai/cb"]
        record = cimd.parse_document(CLAUDE_CIMD, {"client_id": CLAUDE_CIMD, "redirect_uris": uris})
        self.assertEqual(record["name"], "claude.ai")
        record = cimd.parse_document(
            CLAUDE_CIMD, {"client_id": CLAUDE_CIMD, "client_name": "  " + "n" * 300, "redirect_uris": uris}
        )
        self.assertEqual(len(record["name"]), 200)

    def test_bad_documents(self):
        for document in (
            [],
            {"client_id": CLAUDE_CIMD + "/other", "redirect_uris": ["https://a"]},
            {"client_id": CLAUDE_CIMD},
            {"client_id": CLAUDE_CIMD, "redirect_uris": []},
            {"client_id": CLAUDE_CIMD, "redirect_uris": "https://a"},
            {"client_id": CLAUDE_CIMD, "redirect_uris": ["https://a", 3]},
            {"client_id": CLAUDE_CIMD, "redirect_uris": [""]},
        ):
            with self.subTest(document=document), self.assertRaises(UntrustedRequestError):
                cimd.parse_document(CLAUDE_CIMD, document)

    def test_the_real_vendor_documents_pass(self):
        for document in REAL_DOCUMENTS:
            with self.subTest(client_id=document["client_id"]):
                record = cimd.parse_document(document["client_id"], document)
                self.assertEqual(record["redirect_uris"], document["redirect_uris"])

    def test_redirects_must_stay_on_the_clients_host_or_loopback(self):
        for uri in ("https://claude.ai:443/cb", "http://localhost:8080/cb", "http://[::1]/cb", "http://127.0.0.1/"):
            with self.subTest(uri=uri):
                cimd.parse_document(CLAUDE_CIMD, {"client_id": CLAUDE_CIMD, "redirect_uris": [uri]})
        for uri in (
            "https://evil.example/cb",
            "https://chatgpt.com/cb",
            "https://claude.ai.evil.example/cb",
            "https://x@claude.ai/cb",
            "https://claude.ai:8443/cb",
            "https://claude.ai:bad/cb",
            "http://claude.ai/cb",
            "http://evil.example/cb",
            "custom-scheme://claude.ai/cb",
        ):
            document = {"client_id": CLAUDE_CIMD, "redirect_uris": ["https://claude.ai/cb", uri]}
            with self.subTest(uri=uri), self.assertRaises(UntrustedRequestError):
                cimd.parse_document(CLAUDE_CIMD, document)


class LoadClientTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    def test_fetches_once_then_caches(self):
        with patch.object(cimd, "fetch_document", return_value=CLAUDE_DOCUMENT) as fetch:
            first = cimd.load_client(CLAUDE_CIMD)
            second = cimd.load_client(CLAUDE_CIMD)
        fetch.assert_called_once_with("claude.ai", "/oauth/mcp-oauth-client-metadata")
        self.assertEqual(first, second)
        self.assertEqual(first.host, "claude.ai")
        self.assertEqual(first.redirect_uris, ("https://claude.ai/api/mcp/auth_callback",))

    def test_bad_documents_are_not_cached(self):
        with patch.object(cimd, "fetch_document", return_value={"client_id": "x"}) as fetch:
            for _ in range(2):
                with self.assertRaises(UntrustedRequestError):
                    cimd.load_client(CLAUDE_CIMD)
        self.assertEqual(fetch.call_count, 2)

    def test_refused_client_is_never_fetched(self):
        with patch.object(cimd, "fetch_document") as fetch, self.assertRaises(UntrustedRequestError):
            cimd.load_client("https://evil.example/client.json")
        fetch.assert_not_called()
