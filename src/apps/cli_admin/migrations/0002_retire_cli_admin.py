"""Retire the i2g-admin CLI backend.

- ``CliAccessToken`` and ``CliAuthorizationCode`` are dropped with their tables. The stored hashes are destroyed, so
  every CLI token and pending authorization code is revoked.
- ``CliAuditLog`` data is RETAINED. Its ``actor`` foreign key first becomes ``db_constraint=False`` (and
  ``DO_NOTHING``), so deleting a member is never blocked at the database level by archived rows. The model is then
  removed from the migration state only: the ``cli_admin_cliauditlog`` table stays in the database as a read-only
  archive that no code reads or writes.
- Content types and permissions are left alone: deleting the content types would cascade-delete admin ``LogEntry``
  history.

Rolling back to ``0001`` re-creates the real ``actor`` foreign key, so it fails (cleanly, in a transaction) once a
member named by an archived row has been deleted. Clear those first:
``UPDATE cli_admin_cliauditlog SET actor_id = NULL WHERE actor_id NOT IN (SELECT id FROM authn_member)``.

When the compatibility package can go: once every deployed database shows ``cli_admin 0002_retire_cli_admin``
applied, remove ``apps.cli_admin.apps.CliAdminConfig`` from ``INSTALLED_APPS`` and delete ``apps/cli_admin/``. The
archive table and the ``django_migrations`` rows stay behind; dropping ``cli_admin_cliauditlog`` needs an explicit
data-retention decision and its own change.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("cli_admin", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.DeleteModel(name="CliAccessToken"),
        migrations.DeleteModel(name="CliAuthorizationCode"),
        migrations.AlterField(
            model_name="cliauditlog",
            name="actor",
            field=models.ForeignKey(
                blank=True,
                null=True,
                db_constraint=False,
                on_delete=django.db.models.deletion.DO_NOTHING,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.SeparateDatabaseAndState(
            state_operations=[migrations.DeleteModel(name="CliAuditLog")],
            database_operations=[],
        ),
    ]
