"""Remove the admin chat: its conversations and messages, the action requests it proposed and the exports it made.

The public assistant and past-project AI search keep their own tables (``AssistantConversationLog``,
``AssistantMessageLog`` and the token budgets); none of the dropped tables holds their rows. Before the tables go, the
export files are deleted from storage (the private export storage and, for exports from before it, the default
storage), and the queued "delete this export file" jobs, whose handler no longer exists, are deleted too. Storage
failures are logged and skipped: they never stop the migration.
"""

import logging

from django.core.files.storage import default_storage, storages
from django.db import migrations

logger = logging.getLogger(__name__)

EXPORT_PREFIX = "system_intelligence_exports"
CLEANUP_JOB = "system_intelligence.delete_export"


def _walk(storage, path):
    directories, files = storage.listdir(path)
    for name in files:
        yield f"{path}/{name}"
    for directory in directories:
        yield from _walk(storage, f"{path}/{directory}")


def _delete_prefix(storage, label):
    try:
        names = list(_walk(storage, EXPORT_PREFIX))
    except FileNotFoundError:
        return
    except Exception:
        logger.exception("Could not list the admin chat exports in the %s storage; skipped.", label)
        return
    for name in names:
        try:
            storage.delete(name)
        except Exception:
            logger.exception("Could not delete the admin chat export %s from the %s storage; skipped.", name, label)


def delete_export_files(apps, schema_editor):
    try:
        private = storages["system_intelligence_exports"]
    except Exception:
        private = None
    if private is not None:
        _delete_prefix(private, "private export")
    _delete_prefix(default_storage, "default")
    apps.get_model("core", "BackgroundJob").objects.filter(kind=CLEANUP_JOB).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0027_backgroundjob"),
        ("system_intelligence", "0011_single_ai_model"),
    ]

    operations = [
        migrations.RunPython(delete_export_files, migrations.RunPython.noop, elidable=True),
        # Children first; the conversation <-> message foreign-key cycle is broken by removing the summary pointer.
        migrations.DeleteModel(name="SystemIntelligenceExport"),
        migrations.DeleteModel(name="SystemIntelligenceActionRequest"),
        migrations.RemoveField(model_name="chatconversation", name="context_summary_through_message"),
        migrations.DeleteModel(name="ChatMessage"),
        migrations.DeleteModel(name="ChatConversation"),
        # Sized the admin chat's context; nothing else reads it.
        migrations.RemoveField(model_name="llmproviderconfig", name="context_window_tokens"),
    ]
