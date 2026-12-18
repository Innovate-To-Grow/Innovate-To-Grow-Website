"""Upload limits checked before a file is stored: the question's file type and size, and the abuse quotas of DESIGN 11
(per guest principal per form, and per form overall, by count and by bytes). Guest principals are browser sessions,
which cost nothing to replace, so a per-form flood ceiling per client source (a keyed hash of the client IP, set far
above a campus burst) keeps one source from using up the per-form allowance; user-facing limits stay on the
principal. Deleted or replaced temporary uploads keep their row (status ``rejected``, file removed) until the upkeep
purges it, so deleting does not reset a quota. The question's file count and the form total are handled by ``room``
(earlier unsubmitted files make way instead of blocking).
"""

from datetime import timedelta

from django.db.models import Sum

from apps.dynamic_forms.constants import (
    FORM_TEMPORARY_BYTES_PER_HOUR,
    FORM_TEMPORARY_UPLOADS_PER_HOUR,
    FORM_UPLOAD_BYTES_PER_SOURCE_PER_HOUR,
    FORM_UPLOADS_PER_SOURCE_PER_HOUR,
    GUEST_UPLOAD_BYTES_PER_DAY,
    GUEST_UPLOADS_PER_HOUR,
    UploadStatus,
)
from apps.dynamic_forms.services.submissions.common.errors import FormApiError

from .sniff import claimed_type, content_matches

MB = 1024 * 1024
# The largest file any question accepts (``max_file_size_mb`` is at most 25) plus room for the multipart envelope.
MAX_REQUEST_BYTES = 26 * MB
TYPE_LABELS = {"jpeg": "JPG"}
QUOTA_DETAIL = "Too many files were uploaded to this form recently. Try again later."
REQUEST_TOO_LARGE_DETAIL = "This file is too large to upload."
_SOURCE_REF_PREFIX = "dynamic-form-upload-source:"


def _error(code: str, detail: str) -> FormApiError:
    return FormApiError(code, detail)


def check_request_size(content_length) -> None:
    """Refuse an upload request whose declared body exceeds ``MAX_REQUEST_BYTES`` before it is read or spooled."""
    try:
        length = int(content_length or 0)
    except (TypeError, ValueError):
        length = 0
    if length > MAX_REQUEST_BYTES:
        raise _error("file_too_large", REQUEST_TOO_LARGE_DETAIL)


def allowed_types(config: dict) -> list[str]:
    value = config.get("allowed_types")
    return [str(file_type) for file_type in value] if isinstance(value, list | tuple) else []


def max_file_bytes(config: dict) -> int:
    return int(config.get("max_file_size_mb") or 1) * MB


def check_file(file, config: dict) -> tuple[str, str]:
    """``(typed extension, file type)`` of an acceptable file; 400 ``invalid_file`` / ``file_too_large`` else."""
    allowed = allowed_types(config)
    claimed = claimed_type(getattr(file, "name", ""))
    if claimed is None or claimed[1] not in allowed:
        names = ", ".join(TYPE_LABELS.get(file_type, file_type.upper()) for file_type in allowed)
        raise _error("invalid_file", f"This file type is not allowed. Upload one of: {names}.")
    if not file.size:
        raise _error("invalid_file", "This file is empty.")
    if file.size > max_file_bytes(config):
        raise _error("file_too_large", f"Each file must be {config.get('max_file_size_mb')} MB or smaller.")
    if not content_matches(file, claimed[1]):
        raise _error("invalid_file", "The file's content does not match its type. Upload the original file.")
    return claimed


def _total(queryset) -> int:
    return queryset.aggregate(total=Sum("size"))["total"] or 0


def source_ref(request) -> str:
    """A keyed hash of the client address (never stored in clear): only for the per-form flood ceilings."""
    from apps.authn.services.send_verification.rules.hashing import hash_value
    from apps.core.utils.client_ip import client_ip

    return hash_value(f"{_SOURCE_REF_PREFIX}{client_ip(request) or ''}")


def _refuse_over(queryset, *, count: int, size: int, max_count: int, max_bytes: int) -> None:
    if count >= max_count or _total(queryset) + size > max_bytes:
        raise _error("upload_quota_exceeded", QUOTA_DETAIL)


def check_quotas(*, form, principal, size: int, now, source: str = "") -> None:
    """Refuse a new temporary upload that would break a guest, per-source or per-form abuse quota
    (``upload_quota_exceeded``). Removed and replaced files keep counting at their real size for the window."""
    from apps.dynamic_forms.models import DynamicFormUpload

    if principal.is_guest:
        mine = DynamicFormUpload.objects.filter(form=form, member__isnull=True, guest_ref=principal.ref)
        if mine.filter(created_at__gte=now - timedelta(hours=1)).count() >= GUEST_UPLOADS_PER_HOUR:
            raise _error("upload_quota_exceeded", QUOTA_DETAIL)
        if _total(mine.filter(created_at__gte=now - timedelta(days=1))) + size > GUEST_UPLOAD_BYTES_PER_DAY:
            raise _error("upload_quota_exceeded", QUOTA_DETAIL)
    recent = DynamicFormUpload.objects.filter(form=form, created_at__gte=now - timedelta(hours=1)).exclude(
        status=UploadStatus.ATTACHED
    )
    if source:
        from_source = recent.filter(source_ref=source)
        limits = {"max_count": FORM_UPLOADS_PER_SOURCE_PER_HOUR, "max_bytes": FORM_UPLOAD_BYTES_PER_SOURCE_PER_HOUR}
        _refuse_over(from_source, count=from_source.count(), size=size, **limits)
    limits = {"max_count": FORM_TEMPORARY_UPLOADS_PER_HOUR, "max_bytes": FORM_TEMPORARY_BYTES_PER_HOUR}
    _refuse_over(recent, count=recent.count(), size=size, **limits)
