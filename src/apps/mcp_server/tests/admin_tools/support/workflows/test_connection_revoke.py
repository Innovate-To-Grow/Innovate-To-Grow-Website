from django.contrib import admin
from django.urls import reverse

from apps.mcp_server.models import McpAccessToken, McpApproval, McpRefreshToken
from apps.mcp_server.tests.helpers import decide, make_admin, make_connection

from . import EXECUTE, WorkflowTests, args

RECORDS = "mcp_server.McpConnection.records"


class ConnectionRevokeTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.target = make_connection(self.admin)
        self.foreign = make_connection(make_admin("other-grant@example.invalid"))

    def test_grant_read_and_revocation_are_owner_scoped(self):
        rows = self.inspect(RECORDS)["records"]
        self.assertIn(str(self.target.pk), {row["pk"] for row in rows})
        self.assertNotIn(str(self.foreign.pk), {row["pk"] for row in rows})
        self.assertIn("belongs", self.refused("connection.revoke", connection_id=str(self.foreign.pk)))
        self.assertFalse(McpApproval.objects.exists())
        self.foreign.refresh_from_db()
        self.assertFalse(self.foreign.is_revoked)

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

    def test_named_grant_reads_have_no_token_material(self):
        hashes = ("a" * 64, "b" * 64)
        for model, token_hash in zip((McpAccessToken, McpRefreshToken), hashes, strict=True):
            self.assertNotIn(model, admin.site._registry)
            model.objects.create(connection=self.target, token_hash=token_hash, expires_at=self.target.expires_at)
        public = self.inspect(RECORDS, pk=str(self.target.pk))
        self.client.force_login(self.admin)
        response = self.client.get(reverse("admin:mcp_server_mcpconnection_change", args=[self.target.pk]))
        self.assertContains(response, self.target.name)
        for token_hash in hashes:
            self.assertNotIn(token_hash, str(public))
            self.assertNotContains(response, token_hash)
