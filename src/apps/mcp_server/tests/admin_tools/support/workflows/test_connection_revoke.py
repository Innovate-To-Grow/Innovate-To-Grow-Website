from datetime import timedelta
from unittest.mock import patch
from urllib.parse import urlsplit

from django.contrib import admin
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from apps.authn.models import ContactEmail
from apps.mcp_server.models import McpAccessToken, McpApproval, McpConnection, McpRefreshToken
from apps.mcp_server.tests.helpers import decide, make_admin, make_connection

from . import DESCRIBE, EXECUTE, PREVIEW, WorkflowTests, args

RECORDS = "mcp_server.McpConnection.records"


class ConnectionRevokeTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.target = make_connection(self.admin)
        self.foreign = make_connection(make_admin("other-grant@example.invalid"))

    def test_grant_read_and_revocation_match_admin_across_owners(self):
        ContactEmail.objects.create(
            member=self.foreign.owner, email_address="other-grant@example.invalid", email_type="primary"
        )
        rows = self.inspect(RECORDS)["records"]
        self.assertIn(str(self.target.pk), {row["pk"] for row in rows})
        self.assertIn(str(self.foreign.pk), {row["pk"] for row in rows})
        searched = self.inspect(RECORDS, query="other-grant@example.invalid")["records"]
        self.assertEqual([row["pk"] for row in searched], [str(self.foreign.pk)])
        self.assertEqual(searched[0]["owner_label"], str(self.foreign.owner))
        review, result = self.approved(EXECUTE, args("connection.revoke", connection_id=str(self.foreign.pk)))
        self.assertEqual(review["owner_label"], str(self.foreign.owner))
        self.assertEqual(result["status"], "revoked")
        self.foreign.refresh_from_db()
        self.assertTrue(self.foreign.is_revoked)
        self.assertEqual(self.foreign.revoked_by, self.admin)
        self.connection.refresh_from_db()
        self.assertFalse(self.connection.is_revoked)

    def test_grants_outside_the_admin_queryset_are_not_readable_or_revocable(self):
        model_admin = admin.site._registry[McpConnection]
        visible = McpConnection.objects.exclude(pk=self.foreign.pk)
        with patch.object(model_admin, "get_queryset", return_value=visible):
            self.assertNotIn(str(self.foreign.pk), {row["pk"] for row in self.inspect(RECORDS)["records"]})
            self.assertIn("No MCP connection", self.refused("connection.revoke", connection_id=str(self.foreign.pk)))
            self.assertIn(
                "No MCP connection",
                self.refused("connection.revoke_selected", connection_ids=[str(self.target.pk), str(self.foreign.pk)]),
            )
        self.assertFalse(McpApproval.objects.exists())
        self.foreign.refresh_from_db()
        self.assertFalse(self.foreign.is_revoked)

    def test_connection_display_columns_are_described_but_not_queryable(self):
        result = self.inspect(RECORDS)
        self.assertEqual(self.ok(DESCRIBE, {"operation": RECORDS})["columns"], result["columns"])
        for column in ("owner_label", "client_host"):
            with self.subTest(column=column):
                self.assertIn(column, result["columns"])
                self.assertIn(column, self.fails(PREVIEW, args(RECORDS, filters={column: "fixture"})))
                self.assertIn("Cannot order by", self.fails(PREVIEW, args(RECORDS, ordering=[column])))

    @override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
    def test_bulk_requires_typed_approval_and_revokes_only_selected_grants(self):
        self.target.revoke(by=self.admin, reason="Already revoked fixture")
        self.foreign.expires_at = timezone.now() - timedelta(minutes=1)
        self.foreign.save(update_fields=["expires_at"])
        active = make_connection(self.foreign.owner)
        arguments = args(
            "connection.revoke_selected",
            connection_ids=[str(self.target.pk), str(self.foreign.pk), str(active.pk)],
        )
        proposal = self.ok(EXECUTE, arguments)
        self.assertEqual((proposal["preview"]["selected"], proposal["preview"]["will_revoke"]), (3, 2))
        self.client.force_login(self.admin)
        path = urlsplit(proposal["approval_url"]).path
        self.assertContains(self.client.get(path), "revoke connections")
        self.client.post(path, {"decision": "approve", "confirmation_word": "approve"})
        self.assertEqual(self.inspect("approval.status", approval_id=proposal["approval_id"])["status"], "pending")
        self.client.post(path, {"decision": "approve", "confirmation_word": "revoke connections"})
        self.foreign.refresh_from_db()
        self.assertFalse(self.foreign.is_revoked)

        result = self.ok(EXECUTE, arguments)

        self.assertEqual((result["revoked"], result["already_revoked"]), (2, 1))
        self.assertCountEqual(result["connection_ids"], [str(active.pk), str(self.foreign.pk)])
        self.foreign.refresh_from_db()
        active.refresh_from_db()
        self.connection.refresh_from_db()
        self.assertTrue(self.foreign.is_revoked)
        self.assertTrue(active.is_revoked)
        self.assertFalse(self.connection.is_revoked)

    def test_replay_revokes_only_the_reviewed_grant(self):
        action = args("connection.revoke", connection_id=str(self.target.pk))
        proposal = self.ok(EXECUTE, action)
        self.target.refresh_from_db()
        self.assertFalse(self.target.is_revoked)
        decide(proposal, self.admin)
        self.target.touch({"name": "fixture activity"})
        result = self.ok(EXECUTE, action)
        self.assertEqual(result["status"], "revoked")
        self.target.refresh_from_db()
        self.assertTrue(self.target.is_revoked)
        self.assertEqual(self.target.revoked_by, self.admin)
        self.assertFalse(self.connection.is_revoked)
        self.assertFalse(self.foreign.is_revoked)
        self.assertIn("already ended", self.fails(EXECUTE, action))

    def test_changed_grant_identity_requires_a_fresh_approval(self):
        action = args("connection.revoke", connection_id=str(self.foreign.pk))
        proposal = self.ok(EXECUTE, action)
        decide(proposal, self.admin)
        McpConnection.objects.filter(pk=self.foreign.pk).update(name="Renamed after review")
        self.assertIn("reviewed data changed", self.fails(EXECUTE, action))
        self.foreign.refresh_from_db()
        self.assertFalse(self.foreign.is_revoked)

    def test_named_grant_reads_have_no_token_material(self):
        hashes = ("a" * 64, "b" * 64)
        for model, token_hash in zip((McpAccessToken, McpRefreshToken), hashes, strict=True):
            self.assertNotIn(model, admin.site._registry)
            model.objects.create(connection=self.foreign, token_hash=token_hash, expires_at=self.foreign.expires_at)
        public = self.inspect(RECORDS, pk=str(self.foreign.pk))
        proposal = self.ok(EXECUTE, args("connection.revoke", connection_id=str(self.foreign.pk)))
        self.client.force_login(self.admin)
        response = self.client.get(reverse("admin:mcp_server_mcpconnection_change", args=[self.foreign.pk]))
        self.assertContains(response, self.foreign.name)
        for token_hash in hashes:
            self.assertNotIn(token_hash, str(public))
            self.assertNotIn(token_hash, str(proposal))
            self.assertNotContains(response, token_hash)
