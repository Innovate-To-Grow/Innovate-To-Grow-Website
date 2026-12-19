"""Which uploads an answer may reference, and attaching them to the response in the submission's transaction.

An answer may name the principal's own TEMPORARY, unexpired, unquarantined uploads of the same form, version and
question. While editing a response it may also keep that response's already attached files of the same question.
Anything else (another respondent's file, another question or version, an expired or reused upload, a forged id)
does not resolve, so the submission layer reports the question as invalid.
"""

from django.db.models import Q

from apps.dynamic_forms.constants import ScanStatus, UploadStatus
from apps.dynamic_forms.services.submissions.common.errors import submission_conflict
from apps.dynamic_forms.services.submissions.common.principal import owner_lookup


def usable_uploads(*, form, version, field_id: str, principal, upload_ids, now, editing=None) -> dict:
    """``{upload id (str): upload}`` for the ids the answer may use, locked for the submission (others omitted)."""
    from apps.dynamic_forms.models import DynamicFormUpload

    fresh = Q(status=UploadStatus.TEMPORARY, version=version, expires_at__gt=now, **owner_lookup(form, principal))
    allowed = fresh
    if editing is not None:
        allowed = fresh | Q(status=UploadStatus.ATTACHED, response=editing)
    queryset = (
        DynamicFormUpload.objects.select_for_update()
        .filter(allowed, pk__in=list(upload_ids), form=form, field_id=field_id)
        .exclude(scan_status=ScanStatus.QUARANTINED)
    )
    return {str(upload.pk): upload for upload in queryset}


def attach_uploads(uploads, response) -> None:
    """Attach the temporary ``uploads`` to ``response`` exactly once (a concurrent submission that attached one of
    them first makes this one a 409 ``submission_conflict``, rolling the whole submission back)."""
    from apps.dynamic_forms.models import DynamicFormUpload

    pending = [upload.pk for upload in uploads if upload.status == UploadStatus.TEMPORARY]
    if not pending:
        return
    attached = DynamicFormUpload.objects.filter(pk__in=pending, status=UploadStatus.TEMPORARY).update(
        status=UploadStatus.ATTACHED, response=response, expires_at=None, source_ref=""
    )
    if attached != len(pending):
        raise submission_conflict()
