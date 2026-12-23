"""Quarantine or release an attached response file under the current actor's grants."""

from django.core.exceptions import PermissionDenied
from django.db import transaction

from apps.dynamic_forms.access import has_capability
from apps.dynamic_forms.constants import AuditAction, ScanStatus
from apps.dynamic_forms.models import DynamicFormUpload
from apps.dynamic_forms.services.lifecycle import record

REASON_LIMIT = 200
DEFAULT_REASON = "Quarantined by an admin."


def moderation_reason(reason):
    return " ".join(reason.split())[:REASON_LIMIT] or DEFAULT_REASON


def moderate_upload(upload_id, name, reason, actor) -> bool:
    if name not in {"quarantine", "release"}:
        raise ValueError("Unknown moderation action.")
    with transaction.atomic():
        # ``response`` is nullable (an outer join): PostgreSQL refuses FOR UPDATE on it, so lock only the upload row.
        upload = (
            DynamicFormUpload.objects.select_for_update(of=("self",))
            .select_related("form", "response")
            .get(pk=upload_id)
        )
        if not upload.response_id or not all(
            has_capability(actor, upload.form, key) for key in ("view_responses", "review_responses")
        ):
            raise PermissionDenied
        quarantined = upload.scan_status == ScanStatus.QUARANTINED
        if (name == "quarantine") == quarantined:
            return False
        upload.scan_status = ScanStatus.QUARANTINED if name == "quarantine" else ScanStatus.NOT_SCANNED
        upload.quarantine_reason = moderation_reason(reason) if name == "quarantine" else ""
        upload.save(update_fields=["scan_status", "quarantine_reason", "updated_at"])
        record(
            AuditAction.UPLOAD_QUARANTINED if name == "quarantine" else AuditAction.UPLOAD_RELEASED,
            actor=actor,
            form=upload.form,
            target_ref=upload.pk,
            details={"response": upload.response.number, "field": upload.field_id},
        )
    return True
