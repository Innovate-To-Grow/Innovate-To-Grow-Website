from django.test import SimpleTestCase, override_settings

from apps.mcp_server.services.oauth.redirects import callback_url, match_redirect_uri

CLAUDE = "https://claude.ai/api/mcp/auth_callback"
LOOPBACK = ["http://localhost/callback", "http://127.0.0.1/callback", "http://[::1]/cb?x=1"]


class MatchTests(SimpleTestCase):
    def test_https_needs_an_exact_match(self):
        self.assertEqual(match_redirect_uri(CLAUDE, [CLAUDE]), CLAUDE)
        for requested in (CLAUDE + "/", CLAUDE + "?a=1", "https://claude.ai:444/api/mcp/auth_callback", ""):
            with self.subTest(requested=requested):
                self.assertIsNone(match_redirect_uri(requested, [CLAUDE]))

    def test_loopback_matches_any_port(self):
        self.assertEqual(
            match_redirect_uri("http://localhost:53123/callback", LOOPBACK), "http://localhost:53123/callback"
        )
        self.assertEqual(match_redirect_uri("http://127.0.0.1/callback", LOOPBACK), "http://127.0.0.1/callback")
        self.assertEqual(match_redirect_uri("http://[::1]:9/cb?x=1", LOOPBACK), "http://[::1]:9/cb?x=1")

    def test_loopback_keeps_host_path_and_query(self):
        for requested in (
            "http://127.0.0.1:5/other",
            "http://localhost:5/cb?x=1",
            "http://[::1]:9/cb?x=2",
            "https://localhost:5/callback",
            "http://u:p@localhost:5/callback",
            "http://localhost:bad/callback",
            "http://localhost:5/callback#f",
            "http://localhost:5/callback" + "a" * 500,
        ):
            with self.subTest(requested=requested):
                self.assertIsNone(match_redirect_uri(requested, LOOPBACK))

    def test_unsafe_registered_uris_never_match(self):
        for registered in ("http://claude.ai/cb", "https://u:p@claude.ai/cb", "https://claude.ai/cb#x", "app:/cb"):
            with self.subTest(registered=registered):
                self.assertIsNone(match_redirect_uri(registered, [registered]))


@override_settings(BACKEND_URL="https://api.example.edu")
class CallbackUrlTests(SimpleTestCase):
    def test_adds_params_and_iss(self):
        self.assertEqual(
            callback_url(CLAUDE, {"code": "a b", "state": "s&t"}),
            CLAUDE + "?code=a+b&state=s%26t&iss=https%3A%2F%2Fapi.example.edu",
        )

    def test_keeps_an_existing_query_and_drops_empty_values(self):
        self.assertEqual(
            callback_url("http://[::1]:9/cb?x=1", {"error": "access_denied", "state": ""}),
            "http://[::1]:9/cb?x=1&error=access_denied&iss=https%3A%2F%2Fapi.example.edu",
        )
