"""B-S3: the delivery and sheet sync opt-ins on a grant are off unless its owner ticked them, also for a row the previous release
inserts during a rolling deploy."""

from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.mcp_server.models import McpConnection
from apps.mcp_server.tests.helpers import CLAUDE_CIMD, make_admin, make_connection

OPT_INS = {"allow_delivery", "allow_sheet_sync"}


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
        columns = [field for field in McpConnection._meta.local_concrete_fields if field.name not in OPT_INS]

        McpConnection._base_manager._insert([row], fields=columns, using="default")

        saved = McpConnection.objects.get(pk=row.pk)
        self.assertIs(saved.allow_delivery, False)
        self.assertIs(saved.allow_sheet_sync, False)

    def test_a_new_grant_is_not_opted_in(self):
        connection = make_connection(make_admin())
        self.assertIs(connection.allow_delivery, False)
        self.assertIs(connection.allow_sheet_sync, False)
