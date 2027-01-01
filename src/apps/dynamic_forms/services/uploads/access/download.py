"""Reading a submitted attachment for an authorized admin (track H's download view serves the handle).

The only gate a file read passes: the per-form ``download_files`` capability, a file attached to a SUBMITTED
response and referenced by its current answers (files replaced in a respondent edit stay attached for the old
revisions but are never served), and a file that is not quarantined. Files are read through the storage API, never through URLs.
"""

from django.core.exceptions import PermissionDenied

from apps.dynamic_forms.access import has_capability
from apps.dynamic_forms.constants import ResponseStatus, ScanStatus, UploadStatus
from apps.dynamic_forms.models import DynamicFormUpload
from apps.dynamic_forms.services.answers import snapshot_upload_ids

NOT_ALLOWED = "You do not have access to this file."
QUARANTINED = "This file is quarantined and cannot be downloaded."


def get_upload(upload_id):
    """The upload with its form and response, or ``None`` when not found."""
    return DynamicFormUpload.objects.select_related("form", "response").filter(pk=upload_id).first()


def can_download(upload, *, user) -> bool:
    """Whether ``user`` may read ``upload`` (same rule as ``open_upload_for_download``, without opening it)."""
    try:
        _check(upload, user)
    except PermissionDenied:
        return False
    return True


def _check(upload, user) -> None:
    if not upload.file.name:
        raise PermissionDenied(NOT_ALLOWED)
    if not has_capability(user, upload.form, "download_files"):
        raise PermissionDenied(NOT_ALLOWED)
    response = upload.response if upload.response_id else None
    if upload.status != UploadStatus.ATTACHED or response is None or response.status != ResponseStatus.SUBMITTED:
        raise PermissionDenied(NOT_ALLOWED)
    if str(upload.pk) not in snapshot_upload_ids(response.answers):
        raise PermissionDenied(NOT_ALLOWED)
    if upload.scan_status == ScanStatus.QUARANTINED:
        raise PermissionDenied(QUARANTINED)


def open_upload_for_download(upload, *, user):
    """An open binary file handle of ``upload`` for ``user``; ``PermissionDenied`` unless allowed (see module doc).

    A file missing from storage raises the storage's own error (``FileNotFoundError`` on the file system)."""
    _check(upload, user)
    return upload.file.storage.open(upload.file.name, "rb")
