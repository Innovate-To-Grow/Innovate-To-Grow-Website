import json

from django.test import TestCase

from apps.mcp_server.models import McpAccessToken, McpRefreshToken
from apps.mcp_server.models.secrets import generate_secret
from apps.mcp_server.services.oauth.tokens import issue_tokens
from apps.mcp_server.tests.helpers import CLAUDE_CIMD, make_admin, make_connection

URL = "/mcp/oauth/revoke"


class RevokeTests(TestCase):
    def setUp(self):
        self.connection = make_connection(make_admin())
        self.pair = issue_tokens(self.connection)

    def _post(self, **data):
        return self.client.post(URL, {key: value for key, value in data.items() if value is not None})

    def test_revoking_an_access_token_keeps_the_connection(self):
        response = self._post(token=self.pair["access_token"], client_id=CLAUDE_CIMD)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertIsNotNone(McpAccessToken.objects.get().revoked_at)
        self.connection.refresh_from_db()
        self.assertFalse(self.connection.is_revoked)

    def test_revoking_a_refresh_token_ends_the_connection(self):
        response = self._post(token=self.pair["refresh_token"], token_type_hint="refresh_token")
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(McpRefreshToken.objects.get().revoked_at)
        self.connection.refresh_from_db()
        self.assertEqual(self.connection.revoke_reason, "Revoked by the client")

    def test_refresh_token_without_hint_and_as_json(self):
        body = json.dumps({"token": self.pair["refresh_token"]})
        self.assertEqual(self.client.post(URL, body, content_type="application/json").status_code, 200)
        self.connection.refresh_from_db()
        self.assertTrue(self.connection.is_revoked)

    def test_unknown_token_is_still_200(self):
        self.assertEqual(self._post(token=generate_secret("i2gmcp_at_")).status_code, 200)

    def test_another_clients_token_is_left_alone(self):
        response = self._post(token=self.pair["access_token"], client_id="https://chatgpt.com/oauth/client.json")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(McpAccessToken.objects.get().revoked_at)

    def test_missing_token(self):
        response = self._post(client_id=CLAUDE_CIMD)
        self.assertEqual((response.status_code, response.json()["error"]), (400, "invalid_request"))
