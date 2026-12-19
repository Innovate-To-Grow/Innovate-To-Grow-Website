"""Admins with chosen capabilities, submitted responses and attached uploads for the admin tests."""

import hashlib
import uuid

from django.core.files.base import ContentFile
from django.utils import timezone

from apps.dynamic_forms.access import set_grant
from apps.dynamic_forms.constants import ResponseStatus, ScanStatus, SourceKind, UploadStatus
from apps.dynamic_forms.models import DynamicForm, DynamicFormResponse, DynamicFormUpload
from apps.dynamic_forms.services.answers import build_answers_snapshot
from apps.dynamic_forms.tests.helpers import make_admin, question

PDF_BYTES = b"%PDF-1.4 test document"
PNG_BYTES = b"\x89PNG\r\n\x1a\n0000"


def admin_user(name="Ada", **kwargs):
    """An Admin with a unique verified email (no grant on any form)."""
    tag = uuid.uuid4().hex[:8]
    return make_admin(email=f"{name.lower()}-{tag}@example.com", first_name=name, last_name="Tester", **kwargs)


def grant(form, member, *capabilities, by=None):
    """Give ``member`` exactly ``capabilities`` on ``form`` (through the audited service)."""
    set_grant(form, member, list(capabilities), granted_by=by or form.owner or member)
    return member


def file_items():
    """Sample items plus an email (code verification) and a file question."""
    from apps.dynamic_forms.tests.helpers import sample_items

    return [
        *sample_items(),
        question("q_email", "email", "Contact email", verification={"mode": "none", "accept_account_verified": True}),
        question("q_files", "file_upload", "Attachments", config={"max_files": 3}),
    ]


def _next_number(form) -> int:
    form.refresh_from_db(fields=["next_number"])
    number = form.next_number
    DynamicForm.objects.filter(pk=form.pk).update(next_number=number + 1)
    return number


def respond(
    form, version, values=None, *, extras=None, label="Grace Hopper", status=ResponseStatus.SUBMITTED, **fields
):
    """A response on ``version`` with ``values`` keyed by question id (snapshotted like a real submission)."""
    submitted = status == ResponseStatus.SUBMITTED
    defaults = {
        "status": status,
        "number": _next_number(form) if submitted else None,
        "submitted_at": timezone.now() if submitted else None,
        "source_kind": SourceKind.STANDALONE,
        "source_route": f"/forms/{form.slug}",
        "source_title": form.title,
        "respondent_label": label,
    }
    response = DynamicFormResponse.objects.create(form=form, version=version, **{**defaults, **fields})
    response.answers = build_answers_snapshot(version.schema["items"], dict(values or {}), extras or {})
    response.save(update_fields=["answers"])
    return response


def attach(response, field_id="q_files", name="report.pdf", content=PDF_BYTES, **options):
    """An attached upload of ``response`` stored in the (test) private storage; the answers reference it."""
    extension = name.rpartition(".")[2].lower() if "." in name else ""
    upload = DynamicFormUpload(
        id=uuid.uuid4(),
        form=response.form,
        version=response.version,
        field_id=field_id,
        response=response,
        status=options.get("status", UploadStatus.ATTACHED),
        scan_status=options.get("scan_status", ScanStatus.NOT_SCANNED),
        quarantine_reason=options.get("quarantine_reason", ""),
        original_name=name,
        extension=extension,
        content_type=options.get("content_type", "application/pdf"),
        size=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
    )
    upload.file.save("upload", ContentFile(content), save=False)
    upload.save()
    answers = response.answers
    for entry in answers.get("items", []):
        if entry.get("id") == field_id:
            meta = {
                "upload_id": str(upload.pk),
                "name": name,
                "size": len(content),
                "content_type": upload.content_type,
            }
            entry.setdefault("files", []).append(meta)
            entry["value"] = [*(entry.get("value") or []), str(upload.pk)]
    response.answers = answers
    response.save(update_fields=["answers"])
    return upload
