from urllib.parse import parse_qs, urlsplit

from django.test import TestCase
from django.urls import reverse

from apps.mcp_server.models import McpAuthorizationRequest
from apps.mcp_server.services.oauth.urls import issuer, resource_url
from apps.mcp_server.tests.oauth.support import CLAUDE_REDIRECT, CODE_CIMD, authorize_params, patch_fetch, pkce_pair

URL = "/mcp/oauth/authorize"


class AuthorizeTests(TestCase):
    def setUp(self):
        patcher = patch_fetch()
        self.fetch = patcher.start()
        self.addCleanup(patcher.stop)
        _, self.challenge = pkce_pair()

    def _get(self, **overrides):
        return self.client.get(URL, authorize_params(self.challenge, **overrides))

    def _error_redirect(self, response) -> dict:
        self.assertEqual(response.status_code, 302)
        target = urlsplit(response["Location"])
        self.assertEqual(f"{target.scheme}://{target.netloc}{target.path}", CLAUDE_REDIRECT)
        query = {key: values[0] for key, values in parse_qs(target.query).items()}
        self.assertEqual(query["iss"], issuer())
        self.assertEqual(query["state"], "xyz")
        return query

    def test_valid_request_is_stored_and_sent_to_consent(self):
        response = self._get(scope="mcp offline_access mcp", resource=resource_url() + "/")
        authorization = McpAuthorizationRequest.objects.get()
        self.assertRedirects(
            response, reverse("mcp_server:consent", args=[authorization.pk]), fetch_redirect_response=False
        )
        self.assertEqual(authorization.client_name, "Claude")
        self.assertEqual(authorization.redirect_uri, CLAUDE_REDIRECT)
        self.assertEqual(authorization.code_challenge, self.challenge)
        self.assertEqual(authorization.resource, resource_url())
        self.assertEqual(authorization.scope, "mcp offline_access")
        self.assertEqual(response["Cache-Control"], "max-age=0, no-cache, no-store, must-revalidate, private")

    def test_resource_and_scope_are_optional(self):
        response = self._get(resource=None, scope=None, state=None)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(McpAuthorizationRequest.objects.get().state, "")

    def test_loopback_client_any_port(self):
        response = self._get(client_id=CODE_CIMD, redirect_uri="http://127.0.0.1:43210/callback")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(McpAuthorizationRequest.objects.get().redirect_uri, "http://127.0.0.1:43210/callback")

    def test_bad_client_or_redirect_gets_an_error_page_not_a_redirect(self):
        for overrides in (
            {"client_id": None},
            {"client_id": "https://evil.example/client.json"},
            {"redirect_uri": "https://evil.example/cb"},
            {"redirect_uri": None},
        ):
            with self.subTest(overrides=overrides):
                response = self._get(**overrides)
                self.assertEqual(response.status_code, 400)
                self.assertTemplateUsed(response, "mcp_server/oauth/error.html")
        self.assertFalse(McpAuthorizationRequest.objects.exists())

    def test_other_errors_redirect_with_iss_and_state(self):
        cases = [
            ({"response_type": "token"}, "unsupported_response_type"),
            ({"code_challenge_method": "plain"}, "invalid_request"),
            ({"code_challenge": "short"}, "invalid_request"),
            ({"code_challenge": "a" * 129}, "invalid_request"),
            ({"code_challenge": "a" * 42 + "!"}, "invalid_request"),
            ({"resource": "https://evil.example/mcp"}, "invalid_target"),
            ({"scope": "mcp admin"}, "invalid_scope"),
        ]
        for overrides, error in cases:
            with self.subTest(overrides=overrides):
                query = self._error_redirect(self._get(**overrides))
                self.assertEqual(query["error"], error)
                self.assertTrue(query["error_description"])
        self.assertFalse(McpAuthorizationRequest.objects.exists())

    def test_overlong_state_is_refused(self):
        response = self._get(state="s" * 501)
        self.assertEqual(response.status_code, 302)
        self.assertIn("error=invalid_request", response["Location"])
