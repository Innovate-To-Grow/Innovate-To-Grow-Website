"""Drop everything the removed CLI Admin app (``cli_admin``) left in the database.

No-op on a database that never had it. Reversing it restores nothing: the app and its data are gone.
"""

from django.db import migrations


def delete_cli_admin_content_types(apps, schema_editor):
    # Cascades to the app's Permission rows and their group/member grants; LogEntry.content_type is SET_NULL.
    apps.get_model("contenttypes", "ContentType").objects.filter(app_label="cli_admin").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("authn", "0029_scope_form_phone_challenges"),
        ("admin", "0003_logentry_add_action_flag_choices"),
        ("contenttypes", "0002_remove_content_type_name"),
    ]

    operations = [
        migrations.RunSQL("DROP TABLE IF EXISTS cli_admin_cliauditlog", migrations.RunSQL.noop),
        migrations.RunSQL("DROP TABLE IF EXISTS cli_admin_cliauthorizationcode", migrations.RunSQL.noop),
        migrations.RunSQL("DROP TABLE IF EXISTS cli_admin_cliaccesstoken", migrations.RunSQL.noop),
        migrations.RunSQL("DELETE FROM django_migrations WHERE app = 'cli_admin'", migrations.RunSQL.noop),
        migrations.RunPython(delete_cli_admin_content_types, migrations.RunPython.noop),
    ]
