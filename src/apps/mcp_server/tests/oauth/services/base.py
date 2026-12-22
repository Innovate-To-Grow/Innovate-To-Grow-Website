"""An owner with a live grant (a connection and its token pair) next to a bystander's, for the revocation tests."""

from django.test import TestCase

from apps.mcp_server.models import McpAccessToken, McpConnection, McpRefreshToken
from apps.mcp_server.services.oauth.tokens import issue_tokens
from apps.mcp_server.tests.helpers import make_admin, make_connection


class OwnerRevocationTestCase(TestCase):
    def setUp(self):
        self.owner = make_admin("owner@example.com")
        self.connection = make_connection(self.owner)
        self.pair = issue_tokens(self.connection)
        self.bystander = make_connection(make_admin("bystander@example.com"))
        issue_tokens(self.bystander)

    def assert_revoked(self, reason):
        """The owner's connection is revoked for ``reason`` with every token it holds; the bystander's is not."""
        self.connection.refresh_from_db()
        self.assertEqual((self.connection.is_revoked, self.connection.revoke_reason), (True, reason))
        for model in (McpAccessToken, McpRefreshToken):
            with self.subTest(model=model.__name__):
                live = model.objects.filter(connection=self.connection, revoked_at__isnull=True)
                self.assertFalse(live.exists())
        self.assertFalse(McpConnection.objects.get(pk=self.bystander.pk).is_revoked)
        self.assertTrue(McpAccessToken.objects.filter(connection=self.bystander, revoked_at__isnull=True).exists())

    def assert_kept(self):
        self.connection.refresh_from_db()
        self.assertFalse(self.connection.is_revoked)
        self.assertTrue(McpAccessToken.objects.filter(connection=self.connection, revoked_at__isnull=True).exists())
