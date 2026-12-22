"""D-16 (R2-F-12): approving a connection replaces the owner's live connections from the same client and redirect URI,
so reconnecting to change the level leaves no older grant alive, and the consent page says so before approving."""

from datetime import timedelta

from django.contrib.admin.models import LogEntry
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.mcp_server.models import McpConnection
from apps.mcp_server.services.oauth.grants import REPLACED
from apps.mcp_server.tests.helpers import McpTestClient, make_admin, make_connection, make_token
from apps.mcp_server.tests.oauth.support import CODE_CIMD, make_request

APPROVE = {"decision": "approve", "name": "Claude, read only", "access_level": "read", "duration": "8h"}


class ReconnectTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.old = make_connection(self.admin, name="Claude, editing", access_level="write")
        self.old_token = make_token(self.old)
        self.authorization = make_request()
        self.url = reverse("mcp_server:consent", args=[self.authorization.pk])
        self.client.force_login(self.admin)

    def test_the_consent_page_names_the_connection_it_replaces(self):
        local = timezone.localtime(self.old.expires_at)
        expires = f"{local:%b} {local.day}, {local:%Y %H:%M}"

        response = self.client.get(self.url)

        self.assertContains(response, "Replaces your current <bdi>Claude</bdi> connection")
        self.assertContains(response, "(<bdi>Claude, editing</bdi>: Read and edit,")
        self.assertContains(response, f"expires {expires}). Approving ends it at once.")
        self.assertEqual(response.context["replaces"], [self.old])

    def test_only_the_owners_live_connections_from_this_client_and_redirect_are_replaced(self):
        kept = [
            make_connection(self.admin, client_id=CODE_CIMD, client_name="Claude Code"),
            make_connection(self.admin, redirect_uri="http://localhost/callback"),
            make_connection(make_admin("other@example.com")),
            make_connection(self.admin, expires_at=timezone.now() - timedelta(seconds=1)),
        ]
        make_connection(self.admin).revoke(reason="earlier")
        full = make_connection(self.admin, name="Claude, full")

        response = self.client.get(self.url)
        self.assertEqual(response.context["replaces"], [full, self.old])
        self.assertContains(response, "(<bdi>Claude, full</bdi>: Full access,")

        self.client.post(self.url, APPROVE)

        for connection in kept:
            connection.refresh_from_db()
            self.assertIsNone(connection.revoked_at)
        full.refresh_from_db()
        self.assertEqual(full.revoke_reason, REPLACED)

    def test_approving_revokes_the_old_grant_and_its_tokens_stop_working(self):
        self.assertEqual(McpTestClient(self.old_token).post("tools/list").status_code, 200)

        self.assertEqual(self.client.post(self.url, APPROVE).status_code, 200)

        self.old.refresh_from_db()
        self.assertEqual((self.old.revoke_reason, self.old.revoked_by), (REPLACED, self.admin))
        self.assertEqual(McpTestClient(self.old_token).post("tools/list").status_code, 401)
        new = McpConnection.objects.get(revoked_at__isnull=True)
        self.assertEqual((new.name, new.access_level), ("Claude, read only", "read"))
        self.assertEqual(McpTestClient(make_token(new)).post("tools/list").status_code, 200)
        entry = LogEntry.objects.get(object_id=str(new.pk))
        self.assertIn("Replaces: Claude, editing.", entry.change_message)

    def test_denying_keeps_the_old_grant(self):
        self.client.post(self.url, {"decision": "deny"})

        self.old.refresh_from_db()
        self.assertIsNone(self.old.revoked_at)
        self.assertEqual(McpTestClient(self.old_token).post("tools/list").status_code, 200)

    def test_a_first_connection_replaces_nothing(self):
        self.old.revoke(reason="earlier")

        response = self.client.get(self.url)

        self.assertNotContains(response, "Replaces your current")
        self.client.post(self.url, APPROVE)
        entry = LogEntry.objects.get(object_id=str(McpConnection.objects.get(revoked_at__isnull=True).pk))
        self.assertNotIn("Replaces", entry.change_message)
