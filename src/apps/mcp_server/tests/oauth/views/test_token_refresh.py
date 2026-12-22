from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from apps.mcp_server.models import McpAccessToken, McpConnection, McpRefreshToken
from apps.mcp_server.models.secrets import generate_secret, hash_secret
from apps.mcp_server.services.oauth.tokens import REFRESH_REUSE_GRACE, issue_tokens
from apps.mcp_server.tests.helpers import CLAUDE_CIMD, make_admin, make_connection

URL = "/mcp/oauth/token"


class RefreshTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.connection = make_connection(self.admin)
        self.pair = issue_tokens(self.connection)

    def _post(self, **overrides):
        data = {"grant_type": "refresh_token", "refresh_token": self.pair["refresh_token"], "client_id": CLAUDE_CIMD}
        data.update(overrides)
        return self.client.post(URL, {key: value for key, value in data.items() if value is not None})

    def _assert_invalid_grant(self, response):
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "invalid_grant")

    def test_rotation_issues_a_new_pair_and_spends_the_old_refresh_token(self):
        response = self._post()
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertNotEqual(body["refresh_token"], self.pair["refresh_token"])
        old = McpRefreshToken.objects.get(token_hash=hash_secret(self.pair["refresh_token"]))
        self.assertIsNotNone(old.used_at)
        self.assertEqual(McpAccessToken.objects.count(), 2)
        self.pair = body
        self.assertEqual(self._post().status_code, 200)

    def _assert_revoked_for_reuse(self):
        self.connection.refresh_from_db()
        self.assertEqual(self.connection.revoke_reason, "Refresh token reused")

    def test_a_retry_within_the_grace_window_is_refused_without_revoking(self):
        successor = self._post().json()
        response = self._post()
        self._assert_invalid_grant(response)
        self.assertIn("use the refresh token issued with it", response.json()["error_description"])
        self.connection.refresh_from_db()
        self.assertFalse(self.connection.is_revoked)
        self.assertEqual(McpRefreshToken.objects.count(), 2)
        self.pair = successor
        self.assertEqual(self._post().status_code, 200)

    def test_replay_after_the_grace_window_revokes_the_whole_connection(self):
        self.assertEqual(self._post().status_code, 200)
        spent_at = timezone.now() - REFRESH_REUSE_GRACE - timedelta(seconds=1)
        McpRefreshToken.objects.filter(token_hash=hash_secret(self.pair["refresh_token"])).update(used_at=spent_at)
        self._assert_invalid_grant(self._post())
        self._assert_revoked_for_reuse()

    def test_replay_after_the_successor_was_used_revokes_the_whole_connection(self):
        first = self.pair
        self.pair = self._post().json()
        self.assertEqual(self._post().status_code, 200)
        self.pair = first
        self._assert_invalid_grant(self._post())
        self._assert_revoked_for_reuse()

    def test_replay_by_another_client_within_the_window_revokes(self):
        self.assertEqual(self._post().status_code, 200)
        self._assert_invalid_grant(self._post(client_id="https://chatgpt.com/oauth/client.json"))
        self._assert_revoked_for_reuse()

    def test_lost_race_counts_as_replay(self):
        with patch.object(McpRefreshToken, "try_mark_used", return_value=False):
            self._assert_invalid_grant(self._post())
        self.connection.refresh_from_db()
        self.assertTrue(self.connection.is_revoked)

    def test_losing_a_race_to_a_concurrent_refresh_does_not_revoke(self):
        def other_worker_wins(token):
            McpRefreshToken.objects.filter(pk=token.pk).update(used_at=timezone.now())
            return False

        with patch.object(McpRefreshToken, "try_mark_used", autospec=True, side_effect=other_worker_wins):
            self._assert_invalid_grant(self._post())
        self.connection.refresh_from_db()
        self.assertFalse(self.connection.is_revoked)

    def test_missing_parameters(self):
        for overrides in ({"refresh_token": None}, {"client_id": None}):
            response = self._post(**overrides)
            self.assertEqual(response.json()["error"], "invalid_request")

    def test_unknown_or_revoked_token(self):
        self._assert_invalid_grant(self._post(refresh_token=generate_secret("i2gmcp_rt_")))
        McpRefreshToken.objects.update(revoked_at=timezone.now())
        self._assert_invalid_grant(self._post())
        self.connection.refresh_from_db()
        self.assertFalse(self.connection.is_revoked)

    def test_expired_token(self):
        McpRefreshToken.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self._assert_invalid_grant(self._post())

    def test_wrong_client(self):
        self._assert_invalid_grant(self._post(client_id="https://chatgpt.com/oauth/client.json"))

    def test_expired_connection(self):
        McpConnection.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self._assert_invalid_grant(self._post())

    def test_owner_deactivated(self):
        type(self.admin).objects.filter(pk=self.admin.pk).update(is_active=False)
        self._assert_invalid_grant(self._post())
