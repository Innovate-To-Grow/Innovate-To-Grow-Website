"""The hourly MCP purge deletes only what can never be used again, and keeps the audit trail."""

from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from apps.mcp_server.models import (
    McpAccessToken,
    McpAuthorizationCode,
    McpAuthorizationRequest,
    McpCallLog,
    McpConfirmation,
    McpConnection,
    McpRefreshToken,
)
from apps.mcp_server.services.maintenance import NOTHING_PURGED, purge, purge_expired_mcp_records
from apps.mcp_server.tests.helpers import make_admin, make_connection


def _at(minutes):
    return timezone.now() + timedelta(minutes=minutes)


class PurgeTestCase(TestCase):
    def setUp(self):
        self.owner = make_admin()
        self.connection = make_connection(self.owner)
        self.counter = 0

    def _hash(self):
        self.counter += 1
        return f"{self.counter:064d}"

    def token(self, model=McpAccessToken, connection=None, minutes=60, **extra):
        return model.objects.create(
            token_hash=self._hash(), connection=connection or self.connection, expires_at=_at(minutes), **extra
        )

    def code(self, minutes):
        return McpAuthorizationCode.objects.create(
            code_hash=self._hash(),
            connection=self.connection,
            member=self.owner,
            code_challenge="x" * 43,
            redirect_uri="https://claude.ai/api/mcp/auth_callback",
            expires_at=_at(minutes),
        )

    def request_row(self, minutes):
        return McpAuthorizationRequest.objects.create(
            client_id="https://claude.ai/oauth/mcp-oauth-client-metadata",
            redirect_uri="https://claude.ai/api/mcp/auth_callback",
            code_challenge="x" * 43,
            resource="http://localhost:8000/mcp",
            expires_at=_at(minutes),
        )

    def confirmation(self, minutes):
        return McpConfirmation.objects.create(
            code_hash=self._hash(),
            connection=self.connection,
            tool="t",
            arguments_hash="0" * 64,
            expires_at=_at(minutes),
        )


class PurgeTests(PurgeTestCase):
    def test_expired_rows_go_and_live_ones_stay(self):
        live = [self.request_row(5), self.code(1), self.token(), self.token(McpRefreshToken), self.confirmation(5)]
        self.request_row(-1), self.code(-1), self.token(minutes=-1), self.confirmation(-1)
        self.token(McpRefreshToken, minutes=-1)
        self.token(revoked_at=timezone.now())

        result = purge_expired_mcp_records()

        self.assertEqual(
            result, {"requests": 1, "codes": 1, "access_tokens": 2, "refresh_tokens": 1, "confirmations": 1}
        )
        for row in live:
            with self.subTest(model=type(row).__name__):
                self.assertTrue(type(row).objects.filter(pk=row.pk).exists())

    def test_a_used_refresh_token_is_kept_until_it_expires_for_reuse_detection(self):
        used = self.token(McpRefreshToken, used_at=timezone.now())

        self.assertEqual(purge_expired_mcp_records()["refresh_tokens"], 0)
        self.assertTrue(McpRefreshToken.objects.filter(pk=used.pk).exists())

    def test_every_token_of_an_ended_connection_goes_and_the_connection_and_its_calls_stay(self):
        revoked = make_connection(self.owner)
        revoked.revoke(reason="test")
        expired = make_connection(self.owner, hours=-1)
        for connection in (revoked, expired):
            self.token(connection=connection)
            self.token(McpRefreshToken, connection=connection, used_at=timezone.now())
        call = McpCallLog.objects.create(connection=revoked, actor=self.owner, tool="t", status="success")

        result = purge_expired_mcp_records()

        self.assertEqual((result["access_tokens"], result["refresh_tokens"]), (2, 2))
        self.assertEqual(McpConnection.objects.count(), 3)
        self.assertTrue(McpCallLog.objects.filter(pk=call.pk, connection=revoked).exists())

    def test_nothing_to_purge(self):
        self.assertEqual(purge_expired_mcp_records(), NOTHING_PURGED)

    def test_it_deletes_in_batches_and_a_stop_request_ends_it_after_the_batch(self):
        for _ in range(3):
            self.request_row(-1)
            self.code(-1)
        stops = iter([False, True])

        with patch.object(purge, "BATCH_SIZE", 2):
            result = purge_expired_mcp_records(should_stop=lambda: next(stops))

        self.assertEqual(result, {**NOTHING_PURGED, "requests": 3})
        self.assertEqual(McpAuthorizationCode.objects.count(), 3)


class CleanupCommandTests(PurgeTestCase):
    def test_the_command_reports_what_it_removed(self):
        self.request_row(-1)
        self.token(minutes=-1)
        out = StringIO()

        call_command("mcp_server_cleanup", stdout=out)

        self.assertIn("Removed 1 authorization request(s), 0 authorization code(s), 1 access token(s)", out.getvalue())
        self.assertIn("0 refresh token(s) and 0 confirmation code(s).", out.getvalue())
