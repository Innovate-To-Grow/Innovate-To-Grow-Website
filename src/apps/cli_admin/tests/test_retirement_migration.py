"""``cli_admin.0002_retire_cli_admin`` on a database that still holds CLI data.

Tokens and authorization codes are dropped with their tables; the audit log stays behind as an archive table whose
``actor`` column no longer has a foreign-key constraint, so deleting a member it references still works.
"""

import uuid

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

from apps.authn.models import Member
from apps.event.tests.helpers import make_member

BEFORE = [("cli_admin", "0001_initial")]
AFTER = [("cli_admin", "0002_retire_cli_admin")]
TOKEN_TABLE = "cli_admin_cliaccesstoken"
CODE_TABLE = "cli_admin_cliauthorizationcode"
AUDIT_TABLE = "cli_admin_cliauditlog"


def migrate_to(targets):
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(targets)
    return executor.loader.project_state(targets).apps


def table_names():
    return set(connection.introspection.table_names())


class RetireCliAdminMigrationTests(TransactionTestCase):
    def setUp(self):
        self.old_apps = migrate_to(BEFORE)

    def tearDown(self):
        # The archive table is not a model table, so the TransactionTestCase flush never empties it.
        with connection.cursor() as cursor:
            cursor.execute(f"DELETE FROM {connection.ops.quote_name(AUDIT_TABLE)}")  # nosec B608 - constant name
        executor = MigrationExecutor(connection)
        migrate_to(executor.loader.graph.leaf_nodes("cli_admin"))

    def test_tokens_are_dropped_and_the_audit_log_is_kept_without_blocking_member_deletion(self):
        member = make_member(email="cli.user@example.com")
        old_token = self.old_apps.get_model("cli_admin", "CliAccessToken")
        old_code = self.old_apps.get_model("cli_admin", "CliAuthorizationCode")
        old_audit = self.old_apps.get_model("cli_admin", "CliAuditLog")
        old_token.objects.create(token_hash="a" * 64, member_id=member.pk)
        old_code.objects.create(
            code_hash="b" * 64, member_id=member.pk, code_challenge="c" * 43, redirect_uri="http://127.0.0.1:9/cb"
        )
        entry = old_audit.objects.create(
            actor_id=member.pk, action="update", status="success", app_label="projects", model_name="project"
        )

        migrate_to(AFTER)

        tables = table_names()
        self.assertNotIn(TOKEN_TABLE, tables)
        self.assertNotIn(CODE_TABLE, tables)
        self.assertIn(AUDIT_TABLE, tables)
        self.assertEqual(self.archived_actor_ids(entry.pk), [str(member.pk)])

        Member.objects.get(pk=member.pk).delete()

        self.assertFalse(Member.objects.filter(pk=member.pk).exists())
        self.assertEqual(self.archived_actor_ids(entry.pk), [str(member.pk)])

    def test_the_migration_reverses_to_the_original_tables(self):
        migrate_to(AFTER)
        migrate_to(BEFORE)

        self.assertTrue({TOKEN_TABLE, CODE_TABLE, AUDIT_TABLE} <= table_names())

    @staticmethod
    def archived_actor_ids(entry_pk):
        quote = connection.ops.quote_name
        sql = f"SELECT {quote('actor_id')} FROM {quote(AUDIT_TABLE)} WHERE {quote('id')} = %s"  # nosec B608
        # SQLite stores a UUID as 32 hex chars, PostgreSQL as a uuid; normalize both to the canonical string.
        with connection.cursor() as cursor:
            cursor.execute(sql, [entry_pk.hex if connection.vendor == "sqlite" else entry_pk])
            return [str(uuid.UUID(str(row[0]))) for row in cursor.fetchall()]
