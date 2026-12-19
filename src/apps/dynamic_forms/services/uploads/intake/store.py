"""Storing a respondent's temporary upload (``POST .../uploads/``) and removing one (``DELETE .../uploads/<id>/``).

A temporary upload is bound to (form, version, question, principal) and expires after 24 hours; submitting the form
attaches it to the response. Files go to the private ``dynamic_form_files`` storage under a generated key. A new
upload may replace the respondent's own older unsubmitted files of the form (``room``).
"""

import hashlib

from django.db import transaction
from django.utils import timezone

from apps.dynamic_forms.constants import TEMPORARY_UPLOAD_TTL, ScanStatus, UploadStatus
from apps.dynamic_forms.services.schema import resolved_config
from apps.dynamic_forms.services.submissions.common.errors import FormApiError, invalid_request, not_found
from apps.dynamic_forms.services.submissions.common.gate import (
    find_form,
    require_access,
    require_open,
    require_version,
)
from apps.dynamic_forms.services.submissions.common.principal import (
    owner_fields,
    owner_lookup,
    principal_for_request,
)
from apps.dynamic_forms.services.submissions.common.versions import (
    is_member_profile,
    iso,
    questions_by_id,
    version_items,
    version_settings,
)

from .limits import check_file, check_quotas, source_ref
from .names import display_name
from .room import discard_file, reject_uploads, room_for
from .sniff import CONTENT_TYPES


def upload_body(upload) -> dict:
    """What the respondent sees of an upload: never its storage key or a URL."""
    return {
        "id": str(upload.pk),
        "name": upload.original_name,
        "size": upload.size,
        "content_type": upload.content_type,
        "expires_at": iso(upload.expires_at),
        "scan_status": upload.scan_status,
    }


def _file_item(version, field_id) -> dict:
    item = questions_by_id(version_items(version)).get(field_id) if isinstance(field_id, str) else None
    if item is None or item.get("type") != "file_upload" or is_member_profile(item):
        raise invalid_request("This question does not take files.")
    return item


def _sha256(file) -> str:
    digest = hashlib.sha256()
    file.seek(0)
    for chunk in file.chunks():
        digest.update(chunk)
    file.seek(0)
    return digest.hexdigest()


def _store(upload, file) -> None:
    upload.file.save("upload", file, save=False)
    try:
        upload.save()
    except Exception:
        upload.file.storage.delete(upload.file.name)
        raise


def create_upload(request, slug, *, version_id, field_id, file) -> dict:
    """Validate and store ``file`` for question ``field_id``; returns the 201 body."""
    form = find_form(slug)
    require_open(form)
    version = require_version(form, version_id)
    principal = principal_for_request(request)
    require_access(form, principal)
    item = _file_item(version, field_id)
    if file is None:
        raise FormApiError("invalid_file", "Choose a file to upload.")
    config = resolved_config(item)
    extension, file_type = check_file(file, config)
    now = timezone.now()
    source = source_ref(request)
    check_quotas(form=form, principal=principal, size=file.size, now=now, source=source)
    replaced = room_for(
        form=form,
        version=version,
        field_id=item["id"],
        principal=principal,
        size=file.size,
        settings=version_settings(version),
        now=now,
    )
    from apps.dynamic_forms.models import DynamicFormUpload

    upload = DynamicFormUpload(
        form=form,
        version=version,
        field_id=item["id"],
        status=UploadStatus.TEMPORARY,
        scan_status=ScanStatus.NOT_SCANNED,
        original_name=display_name(file.name, extension),
        extension=file_type,
        content_type=CONTENT_TYPES[file_type],
        size=file.size,
        sha256=_sha256(file),
        expires_at=now + TEMPORARY_UPLOAD_TTL,
        source_ref=source,
        **owner_fields(form, principal),
    )
    _store(upload, file)
    reject_uploads(replaced, now=now)
    return upload_body(upload)


def delete_upload(request, slug, upload_id) -> None:
    """Remove the caller's own TEMPORARY upload: the file is deleted now, the row is kept as ``rejected`` (so the
    abuse quotas still count it) until the upkeep purges it. 404 for anything else."""
    from apps.dynamic_forms.models import DynamicFormUpload

    form = find_form(slug)
    principal = principal_for_request(request)
    with transaction.atomic():
        upload = (
            DynamicFormUpload.objects.select_for_update()
            .filter(pk=upload_id, form=form, status=UploadStatus.TEMPORARY, **owner_lookup(form, principal))
            .first()
        )
        if upload is None:
            raise not_found("This file is not available.")
        upload.status = UploadStatus.REJECTED
        upload.expires_at = timezone.now()
        upload.save(update_fields=["status", "expires_at", "updated_at"])
    discard_file(upload)
