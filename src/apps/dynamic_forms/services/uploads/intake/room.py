"""Room for a new temporary upload: the respondent's own earlier, unsubmitted files make way instead of blocking.

The SPA cannot list a respondent's temporary uploads, so files left behind by a reload, a closed tab or a resumed
draft would otherwise block a question (``max_files``) or the form total for up to 24 hours. Instead:

- per question a respondent keeps at most twice ``max_files`` temporary uploads (two open copies of the form still
  work side by side); a new upload replaces the oldest ones beyond that;
- for the form total (``max_total_upload_mb``) only SURPLUS files make way: those beyond the newest ``max_files`` of
  their question (the new file counts as the newest of its own), which one submission can never use together with
  the newer ones. A file that still does not fit is refused (``file_too_large``).

Replaced uploads are handled like a respondent's own DELETE: ``rejected``, file deleted at once, row purged by the
upkeep later (the abuse quotas keep counting it). They are replaced only once the new file is stored.
"""

import logging
from collections import Counter

from django.db import transaction

from apps.dynamic_forms.constants import UploadStatus
from apps.dynamic_forms.services.schema import resolved_config
from apps.dynamic_forms.services.submissions.common.errors import FormApiError
from apps.dynamic_forms.services.submissions.common.principal import owner_lookup
from apps.dynamic_forms.services.submissions.common.versions import questions_by_id, version_items

logger = logging.getLogger(__name__)

MB = 1024 * 1024
QUESTION_RETENTION = 2  # temporary uploads kept per question, in multiples of its max_files


def file_limits(version) -> dict[str, int]:
    """``{question id: max_files}`` of the version's file questions."""
    return {
        item_id: int(resolved_config(item).get("max_files") or 1)
        for item_id, item in questions_by_id(version_items(version)).items()
        if item.get("type") == "file_upload"
    }


def _surplus(kept, *, field_id: str, limits: dict) -> list:
    """The ``kept`` uploads (newest first) beyond the newest ``max_files`` of their question, oldest first."""
    seen = Counter({field_id: 1})
    surplus = []
    for upload in kept:
        seen[upload.field_id] += 1
        if seen[upload.field_id] > limits.get(upload.field_id, 1):
            surplus.append(upload)
    return surplus[::-1]


def plan_room(live, *, field_id: str, size: int, limits: dict, total_limit_mb: int) -> list:
    """The uploads of ``live`` (the principal's temporary uploads of the version, newest first) a new ``size``-byte
    file for ``field_id`` replaces; ``FormApiError`` (``file_too_large``) when it cannot fit the form total."""
    same = [upload for upload in live if upload.field_id == field_id]
    replaced = same[QUESTION_RETENTION * limits.get(field_id, 1) - 1 :]
    kept = [upload for upload in live if upload not in replaced]
    total, limit = size + sum(upload.size for upload in kept), total_limit_mb * MB
    for upload in _surplus(kept, field_id=field_id, limits=limits):
        if total <= limit:
            break
        replaced.append(upload)
        total -= upload.size
    if total > limit:
        raise FormApiError("file_too_large", f"Your files for this form must add up to {total_limit_mb} MB or less.")
    return replaced


def room_for(*, form, version, field_id: str, principal, size: int, settings: dict, now) -> list:
    """The principal's uploads a new file for ``field_id`` will replace (see ``plan_room``)."""
    from apps.dynamic_forms.models import DynamicFormUpload

    live = DynamicFormUpload.objects.filter(
        form=form, version=version, status=UploadStatus.TEMPORARY, expires_at__gt=now, **owner_lookup(form, principal)
    ).order_by("-created_at", "-pk")
    total_limit_mb = int(settings.get("max_total_upload_mb") or 1)
    return plan_room(
        list(live), field_id=field_id, size=size, limits=file_limits(version), total_limit_mb=total_limit_mb
    )


def discard_file(upload) -> None:
    """Delete a rejected upload's stored file; a storage failure is logged (the upkeep retries) and never raised."""
    try:
        upload.file.storage.delete(upload.file.name)
    except Exception as exc:  # noqa: BLE001 - the row is already rejected; the upkeep retries the file.
        logger.warning("Removing a rejected dynamic form upload failed (%s)", type(exc).__name__)


def reject_uploads(uploads, *, now) -> list:
    """Reject those of ``uploads`` that are still temporary (a concurrent submission may have attached one) and
    delete their files; returns the rejected rows."""
    from apps.dynamic_forms.models import DynamicFormUpload

    if not uploads:
        return []
    with transaction.atomic():
        rows = list(
            DynamicFormUpload.objects.select_for_update().filter(
                pk__in=[upload.pk for upload in uploads], status=UploadStatus.TEMPORARY
            )
        )
        DynamicFormUpload.objects.filter(pk__in=[row.pk for row in rows]).update(
            status=UploadStatus.REJECTED, expires_at=now, updated_at=now
        )
    for row in rows:
        discard_file(row)
    return rows
