"""Rollback snapshots: serializer records of what a rollback may write back, fresh reloads, inline children and
everything a delete takes."""

from unittest.mock import patch

from django.db.models.deletion import Collector
from django.test import TestCase

from apps.authn.models import ContactEmail, Member
from apps.mcp_server.models import McpAccessToken, McpConnection
from apps.mcp_server.services.audit import snapshots
from apps.mcp_server.services.audit.snapshots import (
    SnapshotTooLargeError,
    children_of,
    reload_rows,
    rows_for_delete,
    serialize_rows,
)
from apps.mcp_server.tests.helpers import make_admin, make_connection, make_token


class SnapshotTestCase(TestCase):
    def setUp(self):
        self.owner = make_admin(first_name="Ada")
        self.email = ContactEmail.objects.create(
            member=self.owner, email_address="ada@example.com", email_type="primary", verified=True
        )
        self.connection = make_connection(self.owner)
        make_token(self.connection)


class SerializeTests(SnapshotTestCase):
    def test_records_are_json_safe_rows_without_security_fields_and_skip_unsaved_ones(self):
        records = serialize_rows([self.owner, None, Member(pk=None, email="new@example.com")])

        self.assertEqual(len(records), 1)
        self.assertEqual((records[0]["model"], records[0]["pk"]), ("authn.member", str(self.owner.pk)))
        self.assertEqual(records[0]["fields"]["first_name"], "Ada")
        self.assertIsInstance(records[0]["fields"]["created_at"], str)
        # A-S1: a snapshot never holds the password hash, account state or permissions.
        secured = {"password", "last_login", "is_active", "registration_pending", "is_staff", "is_superuser"}
        self.assertFalse((secured | {"groups", "user_permissions"}) & set(records[0]["fields"]))

    def test_rows_a_rollback_never_writes_are_not_snapshotted(self):
        records = serialize_rows([self.owner, self.email, self.connection])

        self.assertEqual([record["model"] for record in records], ["authn.member"])

    def test_nothing_serializes_to_an_empty_list(self):
        self.assertEqual(serialize_rows(None), [])

    def test_too_many_rows_is_refused(self):
        other = make_admin(email="other@example.com")
        with patch.object(snapshots, "MAX_SNAPSHOT_ROWS", 1), self.assertRaises(SnapshotTooLargeError):
            serialize_rows([self.owner, other])


class ReloadTests(SnapshotTestCase):
    def test_reload_reads_what_the_database_holds_and_skips_missing_rows(self):
        Member.objects.filter(pk=self.owner.pk).update(first_name="Eve")
        gone = ContactEmail.objects.create(member=self.owner, email_address="b@example.com", email_type="secondary")
        ContactEmail.objects.filter(pk=gone.pk).delete()

        fresh = reload_rows([self.owner, None, Member(pk=None), gone])

        self.assertEqual([row.first_name for row in fresh], ["Eve"])
        self.assertEqual(reload_rows(None), [])


class ChildrenTests(SnapshotTestCase):
    def test_children_are_the_rows_pointing_at_the_object(self):
        other = make_admin(email="other@example.com")
        ContactEmail.objects.create(member=other, email_address="o@example.com", email_type="primary")

        self.assertEqual(children_of(self.owner, [ContactEmail]), [self.email])
        self.assertEqual(children_of(self.owner, [McpAccessToken]), [])
        self.assertEqual(children_of(self.connection, [McpAccessToken]), list(McpAccessToken.objects.all()))


class DeleteRowsTests(SnapshotTestCase):
    def test_nothing_to_delete(self):
        self.assertEqual(rows_for_delete([]), [])

    def test_every_cascaded_row_is_listed_parents_first(self):
        rows = rows_for_delete([self.owner])
        kinds = [type(row) for row in rows]

        self.assertEqual(kinds[0], Member)
        # Sign-in contacts, MCP grants and tokens go with the member but are never snapshotted (a rollback never
        # writes them back).
        self.assertEqual(set(kinds), {Member})
        left_out = {"authn.contactemail", "mcp_server.mcpconnection", "mcp_server.mcpaccesstoken"}
        self.assertEqual(set(rows.left_out), left_out)
        self.assertEqual(Member.objects.filter(pk=self.owner.pk).count(), 1)

    def test_restorable_cascades_keep_parents_first(self):
        with patch.object(snapshots, "is_restorable", return_value=True):
            kinds = [type(row) for row in rows_for_delete([self.owner])]

        self.assertEqual(set(kinds), {Member, ContactEmail, McpConnection, McpAccessToken})
        self.assertLess(kinds.index(McpConnection), kinds.index(McpAccessToken))

    def test_fast_deleted_rows_are_included(self):
        def can_fast_delete(collector, objs, from_field=None):
            return getattr(objs, "model", None) is McpAccessToken

        with (
            patch.object(Collector, "can_fast_delete", can_fast_delete),
            patch.object(snapshots, "is_restorable", return_value=True),
        ):
            rows = rows_for_delete([self.connection])

        # Recreated in this order, the connection (the parent) comes before its fast-deleted token.
        self.assertEqual([type(row) for row in rows], [McpConnection, McpAccessToken])

    def test_a_delete_too_large_to_snapshot_is_refused(self):
        with patch.object(snapshots, "MAX_SNAPSHOT_ROWS", 1), self.assertRaises(SnapshotTooLargeError) as error:
            rows_for_delete([self.connection])

        self.assertIn("Deleting this removes 2 rows", str(error.exception))
