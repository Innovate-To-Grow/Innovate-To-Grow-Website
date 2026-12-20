"""Deleting an Admin who connected an AI client: their MCP connections and its secrets go with them.

A connection exists only for its owner, and its admin revokes rather than deletes, so without the sign-in record
exception the member delete page would list it as "lacking permissions" and answer 403. The MCP call log and the
approval requests are the audit trail: their rows stay, with the connection and actor set to null.
"""

from datetime import timedelta

from django.apps import apps
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.authn.admin.members.member.deletion import SIGN_IN_RECORD_MODELS
from apps.authn.models import Member
from apps.authn.tests.admin.members.security.admins.fixtures import AdminPeersCase
from apps.mcp_server.models import (
    McpApproval,
    McpAuthorizationCode,
    McpCallLog,
    McpConnection,
    McpRefreshToken,
)
from apps.mcp_server.tests.helpers import make_connection, make_token


def add_mcp_records(member):
    connection = make_connection(member)
    make_token(connection)
    soon = timezone.now() + timedelta(hours=1)
    McpRefreshToken.objects.create(token_hash="r" * 64, connection=connection, expires_at=soon)
    McpAuthorizationCode.objects.create(
        code_hash="c" * 64, connection=connection, member=member, code_challenge="x" * 43, redirect_uri="https://a.b/c"
    )
    McpApproval.objects.create(connection=connection, tool="delete_record", arguments_hash="0" * 64, expires_at=soon)
    return McpCallLog.objects.create(connection=connection, actor=member, tool="search_records", status="success")


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
class AdminWithMcpConnectionDeleteTests(AdminPeersCase):
    def setUp(self):
        super().setUp()
        self.call = add_mcp_records(self.other_admin)

    def test_the_delete_page_lacks_no_permission(self):
        response = self.client.get(reverse("admin:authn_member_delete", args=[self.other_admin.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.context["perms_lacking"]), set())

    def test_delete_removes_the_connection_and_keeps_the_audit_trail(self):
        url = reverse("admin:authn_member_delete", args=[self.other_admin.pk])

        response = self.client.post(url, {"post": "yes"})

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Member.objects.filter(pk=self.other_admin.pk).exists())
        self.assertFalse(McpConnection.objects.exists())
        self.assertFalse(McpAuthorizationCode.objects.exists())
        self.call.refresh_from_db()
        self.assertIsNone(self.call.connection_id)
        self.assertIsNone(self.call.actor_id)
        self.assertIsNone(McpApproval.objects.get().connection_id)


class SignInRecordLabelsTests(SimpleTestCase):
    def test_every_label_names_a_real_model(self):
        for label in SIGN_IN_RECORD_MODELS:
            with self.subTest(label=label):
                self.assertEqual(apps.get_model(label)._meta.label, label)
