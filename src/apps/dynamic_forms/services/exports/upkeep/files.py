"""Remove private files when their rows go.

Whenever an upload or export row is deleted (the cleanup, an admin deleting responses or an export, a cascade from
a deleted form), its stored file is deleted once the transaction commits, so a rolled-back deletion never loses a
file that is still referenced. Deleting is best effort: a failure is logged without the key (it names the form) and
leaves an orphan, never an error for the caller.
"""

import logging

from django.db import transaction
from django.db.models.signals import post_delete

logger = logging.getLogger(__name__)
DISPATCH_PREFIX = "dynamic_forms.upkeep.files"


def delete_stored_file(storage, name: str) -> bool:
    """Delete ``name`` from ``storage``; True when it is gone (or was never there)."""
    if not name:
        return False
    try:
        storage.delete(name)
    except FileNotFoundError:
        return True
    except Exception as exc:  # noqa: BLE001 - storage backends raise many types; an orphan is not fatal.
        logger.warning("Could not delete a dynamic forms file (%s)", type(exc).__name__)
        return False
    return True


def _delete_file_after_commit(sender, instance, **kwargs) -> None:
    field = getattr(instance, "file", None)
    name = getattr(field, "name", "") or ""
    if not name:
        return
    storage = field.storage
    transaction.on_commit(lambda: delete_stored_file(storage, name), robust=True)


def connect_file_cleanup() -> None:
    """Connect the receivers (``DynamicFormsConfig.ready()``; idempotent)."""
    from apps.dynamic_forms.models import DynamicFormExport, DynamicFormUpload

    for model in (DynamicFormUpload, DynamicFormExport):
        post_delete.connect(
            _delete_file_after_commit,
            sender=model,
            dispatch_uid=f"{DISPATCH_PREFIX}.{model._meta.model_name}",
        )
