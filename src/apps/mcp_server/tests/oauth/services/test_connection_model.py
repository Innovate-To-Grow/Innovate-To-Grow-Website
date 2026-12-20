"""B-S3: the delivery opt-in on a grant is off unless its owner ticked it, also for a row the previous release
inserts during a rolling deploy."""

from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.mcp_server.models import McpConnection
from apps.mcp_server.tests.helpers import CLAUDE_CIMD, make_admin, make_connection


class DeliveryOptInDefaultTests(TestCase):
    def test_a_row_inserted_without_the_column_is_not_opted_in(self):
        """The release before this column inserts connections without it; the database fills in False."""
        row = McpConnection(
            name="Old release",
            owner=make_admin(),
            client_id=CLAUDE_CIMD,
            redirect_uri="https://claude.ai/api/mcp/auth_callback",
            resource="https://api.example.org/mcp",
            access_level=McpConnection.AccessLevel.FULL,
            expires_at=timezone.now() + timedelta(hours=1),
        )
        columns = [field for field in McpConnection._meta.local_concrete_fields if field.name != "allow_delivery"]

        McpConnection._base_manager._insert([row], fields=columns, using="default")

        self.assertIs(McpConnection.objects.get(pk=row.pk).allow_delivery, False)

    def test_a_new_grant_is_not_opted_in(self):
        self.assertIs(make_connection(make_admin()).allow_delivery, False)
