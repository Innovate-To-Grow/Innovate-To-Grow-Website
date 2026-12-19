"""Private storage for respondent uploads and response exports.

Files live on the ``dynamic_form_files`` storage alias: a local directory outside ``media`` in development and the
private export bucket (signed URLs, ``private, no-store``) in production. They are never served from the public media
storage. Keys are generated here and never contain the respondent's file name.

The model fields reference these functions by dotted path, so their names are part of the migration history.
"""

import os
import re

from django.core.exceptions import SuspiciousFileOperation
from django.core.files.storage import storages
from django.utils.text import get_valid_filename

STORAGE_ALIAS = "dynamic_form_files"
KEY_PREFIX = "dynamic_forms"
UPLOAD_PREFIX = f"{KEY_PREFIX}/uploads"
EXPORT_PREFIX = f"{KEY_PREFIX}/exports"
_EXTENSION_RE = re.compile(r"^[a-z0-9]{1,10}$")


def private_form_storage():
    return storages[STORAGE_ALIAS]


def upload_path(instance, filename):
    """``dynamic_forms/uploads/<form>/<upload>/file.<ext>``: the respondent's file name is never part of the key."""
    extension = (instance.extension or "").lower()
    suffix = f".{extension}" if _EXTENSION_RE.fullmatch(extension) else ""
    return f"{UPLOAD_PREFIX}/{instance.form_id}/{instance.id}/file{suffix}"


def export_path(instance, filename):
    """``dynamic_forms/exports/<form>/<export>/<file name>`` with a sanitized, generated file name."""
    try:
        name = get_valid_filename(os.path.basename(filename or ""))
    except SuspiciousFileOperation:
        name = "export"
    return f"{EXPORT_PREFIX}/{instance.form_id}/{instance.id}/{name}"
