import json
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from apps.mcp_server.models import McpAccessToken, McpAuthorizationCode, McpConnection, McpRefreshToken
from apps.mcp_server.models.secrets import hash_secret
from apps.mcp_server.services.oauth.urls import resource_url
from apps.mcp_server.tests.helpers import CLAUDE_CIMD, make_admin
from apps.mcp_server.tests.oauth.support import CLAUDE_REDIRECT, make_code, pkce_pair

URL = "/mcp/oauth/token"


class CodeExchangeTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.verifier, challenge = pkce_pair()
        self.code = make_code(self.admin, challenge=challenge)
        self.connection = McpConnection.objects.get()

    def _post(self, **overrides):
        data = {
            "grant_type": "authorization_code",
            "code": self.code,
            "redirect_uri": CLAUDE_REDIRECT,
            "code_verifier": self.verifier,
            "client_id": CLAUDE_CIMD,
            "resource": resource_url(),
            **overrides,
        }
        return self.client.post(URL, {key: value for key, value in data.items() if value is not None})

    def _assert_error(self, response, error):
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], error)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertFalse(McpAccessToken.objects.exists())

    def test_success_issues_a_token_pair(self):
        response = self._post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual((response["Cache-Control"], response["Pragma"]), ("no-store", "no-cache"))
        body = response.json()
        self.assertEqual((body["token_type"], body["scope"]), ("Bearer", "mcp"))
        self.assertTrue(3590 <= body["expires_in"] <= 3600)
        self.assertTrue(body["access_token"].startswith("i2gmcp_at_"))
        access = McpAccessToken.objects.get(token_hash=hash_secret(body["access_token"]))
        refresh = McpRefreshToken.objects.get(token_hash=hash_secret(body["refresh_token"]))
        self.assertEqual((access.connection, refresh.connection), (self.connection, self.connection))
        self.assertEqual(refresh.expires_at, self.connection.expires_at)

    def test_access_token_never_outlives_the_connection(self):
        McpConnection.objects.update(expires_at=timezone.now() + timedelta(minutes=10))
        body = self._post().json()
        self.assertLessEqual(body["expires_in"], 600)

    def test_json_body_and_no_resource(self):
        data = {
            "grant_type": "authorization_code",
            "code": self.code,
            "redirect_uri": CLAUDE_REDIRECT,
            "code_verifier": self.verifier,
            "client_id": CLAUDE_CIMD,
            "extra": 1,
        }
        response = self.client.post(URL, json.dumps(data), content_type="application/json")
        self.assertEqual(response.status_code, 200)

    def test_bad_json_bodies(self):
        for body in ("{", "[1]"):
            response = self.client.post(URL, body, content_type="application/json")
            self.assertEqual(response.json()["error"], "invalid_request")

    def test_grant_type_errors(self):
        self._assert_error(self._post(grant_type=None), "invalid_request")
        self._assert_error(self._post(grant_type="password"), "unsupported_grant_type")
        self.assertEqual(self.client.get(URL).status_code, 405)

    def test_missing_or_unknown_code(self):
        self._assert_error(self._post(code=None), "invalid_request")
        self._assert_error(self._post(code="i2gmcp_ac_nope"), "invalid_grant")

    def test_every_failure_burns_the_code(self):
        cases = [
            ({"code_verifier": "wrong" * 10}, "invalid_grant"),
            ({"redirect_uri": CLAUDE_REDIRECT + "x"}, "invalid_grant"),
            ({"client_id": "https://chatgpt.com/oauth/client.json"}, "invalid_grant"),
            ({"resource": "https://evil.example/mcp"}, "invalid_target"),
            ({"code_verifier": None}, "invalid_request"),
        ]
        for overrides, error in cases:
            with self.subTest(overrides=overrides):
                verifier, challenge = pkce_pair()
                self.verifier, self.code = verifier, make_code(self.admin, challenge=challenge)
                self._assert_error(self._post(**overrides), error)
                self._assert_error(self._post(), "invalid_grant")

    def test_reuse_is_refused_and_revokes_the_connection(self):
        self.assertEqual(self._post().status_code, 200)
        McpAccessToken.objects.all().delete()
        self._assert_error(self._post(), "invalid_grant")
        self.connection.refresh_from_db()
        self.assertEqual(self.connection.revoke_reason, "Authorization code reused")

    def test_expired_code(self):
        McpAuthorizationCode.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self._assert_error(self._post(), "invalid_grant")

    def test_revoked_connection(self):
        self.connection.revoke(reason="test")
        self._assert_error(self._post(), "invalid_grant")

    def test_owner_no_longer_admin(self):
        type(self.admin).objects.filter(pk=self.admin.pk).update(is_staff=False)
        self._assert_error(self._post(), "invalid_grant")

    def test_non_ascii_verifier(self):
        self._assert_error(self._post(code_verifier="é" * 43), "invalid_grant")

    def test_concurrent_burn_is_refused(self):
        with patch.object(McpAuthorizationCode, "try_mark_used", return_value=False):
            self._assert_error(self._post(), "invalid_grant")
