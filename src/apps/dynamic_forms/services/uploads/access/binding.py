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


def _eligible_uploads(*, form, version, owner, upload_ids, now, editing=None):
    from apps.dynamic_forms.models import DynamicFormUpload

    allowed = Q(status=UploadStatus.TEMPORARY, version=version, expires_at__gt=now, **owner)
    if editing is not None:
        allowed |= Q(status=UploadStatus.ATTACHED, response=editing)
    return DynamicFormUpload.objects.filter(allowed, pk__in=upload_ids, form=form).exclude(
        scan_status=ScanStatus.QUARANTINED
    )


def draft_uploads(*, form, draft, upload_ids, now) -> dict:
    """Only the draft owner's current temporary uploads. Recheck under lock at submission."""
    if not upload_ids or draft.member_id is None or draft.version_id != form.published_version_id:
        return {}
    queryset = _eligible_uploads(
        form=form, version=draft.version, owner={"member_id": draft.member_id}, upload_ids=upload_ids, now=now
    )
    return {(upload.field_id, str(upload.pk)): upload for upload in queryset}


def usable_uploads(*, form, version, field_id: str, principal, upload_ids, now, editing=None) -> dict:
    """``{upload id (str): upload}`` for the ids the answer may use, locked for the submission (others omitted)."""
    queryset = (
        _eligible_uploads(
            form=form,
            version=version,
            owner=owner_lookup(form, principal),
            upload_ids=upload_ids,
            now=now,
            editing=editing,
        )
        .filter(field_id=field_id)
        .select_for_update()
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
