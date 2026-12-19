"""After the request: retry a failed export, delete one, audit a download and describe its progress.

Only the requester may act on an export (the admin answers 404 to anyone else before calling these). Retrying needs
the same capabilities as requesting; deleting does not, so someone whose access was revoked can still remove their
own file. The stored file itself is removed after the deletion commits (``upkeep.files``).
"""

import uuid

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.dynamic_forms.constants import AuditAction, ExportStatus
from apps.dynamic_forms.models import DynamicFormExport
from apps.dynamic_forms.services.lifecycle import record

from .access import is_requester, require_export_capabilities
from .create import lock_requester_quota
from .dispatch import dispatch_export, export_dedupe_key

NOT_RETRYABLE = "Only a failed export can be retried."
NOT_YOURS = "Only the person who requested this export can do that."


def _require_requester(export, actor) -> None:
    if not is_requester(export, actor):
        raise PermissionDenied(NOT_YOURS)


def retry_export(export, *, actor) -> DynamicFormExport:
    """Queue a failed export again: same frozen selection, fresh progress, a new job (new dedupe key)."""
    _require_requester(export, actor)
    require_export_capabilities(actor, export.form, export.format)
    with transaction.atomic():
        lock_requester_quota(actor)
        locked = DynamicFormExport.objects.select_for_update().filter(pk=export.pk).first()
        if locked is None or locked.status != ExportStatus.FAILED:
            raise ValueError(NOT_RETRYABLE)
        now = timezone.now()
        DynamicFormExport.objects.filter(pk=locked.pk).update(
            status=ExportStatus.QUEUED,
            processed=0,
            error="",
            omissions=[],
            file="",
            filename="",
            size=0,
            started_at=None,
            completed_at=None,
            expires_at=None,
            updated_at=now,
        )
        record(
            AuditAction.EXPORT_REQUESTED,
            actor=actor,
            form=export.form,
            target_ref=export.pk,
            details={"format": locked.format, "scope": locked.scope, "responses": locked.total, "retry": True},
        )
        dispatch_export(locked, dedupe_key=export_dedupe_key(locked, retry_token=uuid.uuid4().hex[:12]))
    export.refresh_from_db()
    return export


def delete_export(export, *, actor) -> None:
    """Delete ``export`` (and, once committed, its stored file); audited."""
    _require_requester(export, actor)
    with transaction.atomic():
        record(
            AuditAction.EXPORT_DELETED,
            actor=actor,
            form=export.form,
            target_ref=export.pk,
            details={"format": export.format, "scope": export.scope, "status": export.status},
        )
        export.delete()


def record_download(export, *, actor) -> None:
    record(
        AuditAction.EXPORT_DOWNLOADED,
        actor=actor,
        form=export.form,
        target_ref=export.pk,
        details={"format": export.format, "size": export.size, "responses": export.processed},
    )


def progress_percent(export) -> int:
    if export.status in (ExportStatus.COMPLETED, ExportStatus.EXPIRED):
        return 100
    if not export.total:
        return 0
    return max(0, min(100, int(export.processed * 100 / export.total)))


def status_payload(export, *, download_url=None) -> dict:
    """The status document the admin polls (no answers, file names of respondents or storage keys)."""
    return {
        "id": str(export.pk),
        "status": export.status,
        "status_label": export.get_status_display(),
        "processed": export.processed,
        "total": export.total,
        "percent": progress_percent(export),
        "filename": export.filename,
        "size": export.size,
        "error": export.error,
        "omissions_count": len(export.omissions) if isinstance(export.omissions, list) else 0,
        "expires_at": export.expires_at.isoformat() if export.expires_at else None,
        "download_url": download_url,
    }
