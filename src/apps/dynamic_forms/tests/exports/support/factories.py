"""Versions, submitted responses and attached uploads for the export tests (no submission API involved).

``make_version`` stores a version directly, so a test can build histories the publish rules would refuse (an id
reused with an incompatible type); every item list still goes through the real schema normalizer.
"""

import hashlib
import uuid

from django.core.files.base import ContentFile
from django.utils import timezone

from apps.dynamic_forms.constants import ResponseStatus, ScanStatus, SourceKind, UploadStatus
from apps.dynamic_forms.models import DynamicForm, DynamicFormResponse, DynamicFormUpload, DynamicFormVersion
from apps.dynamic_forms.services.answers import build_answers_snapshot
from apps.dynamic_forms.services.lifecycle.rules import schema_digest
from apps.dynamic_forms.services.schema import validate_items

CONTENT_TYPES = {"pdf": "application/pdf", "docx": "application/octet-stream", "png": "image/png", "txt": "text/plain"}


def make_version(form, number, items, *, publish=True) -> DynamicFormVersion:
    """Version ``number`` of ``form`` with ``items`` (normalized); optionally made the published version."""
    normalized = validate_items(items, access_mode=form.access_mode)
    schema = {"items": normalized}
    version = DynamicFormVersion.objects.create(
        form=form, number=number, schema=schema, settings={}, schema_digest=schema_digest(schema)
    )
    if publish:
        DynamicForm.objects.filter(pk=form.pk).update(published_version=version, lifecycle_state="published")
        form.refresh_from_db()
    return version


def publish_items(form, items) -> DynamicFormVersion:
    """The next version of ``form`` with ``items``; the draft follows it."""
    number = (form.versions.order_by("-number").values_list("number", flat=True).first() or 0) + 1
    version = make_version(form, number, items)
    DynamicForm.objects.filter(pk=form.pk).update(draft_schema=version.schema)
    form.refresh_from_db()
    return version


def _next_number(form) -> int:
    form.refresh_from_db(fields=["next_number"])
    number = form.next_number
    DynamicForm.objects.filter(pk=form.pk).update(next_number=number + 1)
    return number


def respond(form, version, values=None, *, files=None, extras=None, member=None, label="", **fields):
    """A submitted response on ``version``. ``files`` maps a file question id to ``[(name, bytes, options)]``
    (options: ``status``, ``scan_status``, ``store`` = False to leave the stored file out, ``sha256``)."""
    defaults = {
        "status": ResponseStatus.SUBMITTED,
        "number": _next_number(form),
        "submitted_at": timezone.now(),
        "source_kind": SourceKind.STANDALONE,
        "source_route": f"/forms/{form.slug}",
        "source_title": form.title,
        "member": member,
        "member_ref": member.pk if member is not None else None,
        "respondent_label": label or "Guest",
    }
    response = DynamicFormResponse.objects.create(form=form, version=version, **{**defaults, **fields})
    values, extras = dict(values or {}), {key: dict(value) for key, value in (extras or {}).items()}
    for field_id, specs in (files or {}).items():
        uploads = [attach_upload(response, field_id, name, content, **options) for name, content, options in specs]
        values[field_id] = [str(upload.pk) for upload in uploads]
        references = [{"upload_id": str(u.pk), "name": u.original_name, "size": u.size} for u in uploads]
        extras.setdefault(field_id, {})["files"] = references
    response.answers = build_answers_snapshot(version.schema["items"], values, extras)
    response.save(update_fields=["answers"])
    return response


def attach_upload(response, field_id, name, content=b"%PDF-1.4 test", **options) -> DynamicFormUpload:
    """``options["extension"]`` is the stored file type (the intake stores "jpeg" for "photo.jpg")."""
    extension = options.get("extension", name.rpartition(".")[2].lower() if "." in name else "")
    upload = DynamicFormUpload(
        id=uuid.uuid4(),
        form=response.form,
        version=response.version,
        field_id=field_id,
        response=response,
        status=options.get("status", UploadStatus.ATTACHED),
        scan_status=options.get("scan_status", ScanStatus.NOT_SCANNED),
        original_name=name,
        extension=extension,
        content_type=CONTENT_TYPES.get(extension, "application/octet-stream"),
        size=len(content),
        sha256=options.get("sha256", hashlib.sha256(content).hexdigest()),
    )
    upload.file.save("upload", ContentFile(content), save=False)
    if options.get("store") is False:
        upload.file.storage.delete(upload.file.name)
    upload.save()
    return upload
