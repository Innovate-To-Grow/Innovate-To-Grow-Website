"""Retention of respondent uploads (DESIGN 11). Attached files of submitted responses are never deleted here.

- Temporary uploads that were never submitted go 24 hours after they were created (``expires_at``; an expired one
  can no longer be attached to a response).
- Rejected uploads (a respondent removed the file) lost their file at once (``services.uploads.delete_upload``);
  their row stays for the guest abuse quotas, which look back one day, and is purged after that.

Rows are deleted here; their files follow once each batch commits (``files.py``).
"""

from django.db.models import Q

from apps.dynamic_forms.constants import TEMPORARY_UPLOAD_TTL, UploadStatus
from apps.dynamic_forms.models import DynamicFormUpload

from .batches import delete_in_batches

# The longest window the upload quotas count (``services.uploads.intake.limits``: per hour and per day).
QUOTA_WINDOW = TEMPORARY_UPLOAD_TTL


def expired_temporary_uploads(now):
    return DynamicFormUpload.objects.filter(status=UploadStatus.TEMPORARY).filter(
        Q(expires_at__lte=now) | Q(expires_at__isnull=True, created_at__lte=now - TEMPORARY_UPLOAD_TTL)
    )


def purgeable_rejected_uploads(now):
    return DynamicFormUpload.objects.filter(status=UploadStatus.REJECTED, created_at__lte=now - QUOTA_WINDOW)


def purge_temporary_uploads(*, now, dry_run=False, should_stop=None) -> int:
    return delete_in_batches(expired_temporary_uploads(now), dry_run=dry_run, should_stop=should_stop)


def purge_rejected_uploads(*, now, dry_run=False, should_stop=None) -> int:
    return delete_in_batches(purgeable_rejected_uploads(now), dry_run=dry_run, should_stop=should_stop)
