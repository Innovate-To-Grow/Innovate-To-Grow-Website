"""Quarantine or release one attached file (``review_responses``, and ``view_responses``: the page names the file
of a response). A quarantined file cannot be downloaded or exported until it is released; both changes are
confirmed on their own page and audited (no file name in the event). There is no automatic scanner yet, so a
released file goes back to "not scanned"."""

from django.contrib import messages
from django.db import transaction
from django.http import Http404, HttpResponseNotAllowed, HttpResponseRedirect

from ...constants import AuditAction, ScanStatus
from ...models import DynamicFormUpload
from ...services.lifecycle import record
from ..common import confirm_page, require, require_admin, response_change_url

REASON_LIMIT = 200
DEFAULT_REASON = "Quarantined by an admin."

PAGES = {
    "quarantine": {
        "title": "Quarantine this file",
        "button": "Quarantine",
        "danger": True,
        "paragraphs": ["Nobody can download or export the file until it is released. The file itself is kept."],
        "reason_field": True,
    },
    "release": {
        "title": "Release this file",
        "button": "Release",
        "paragraphs": ["Admins who may download files can download and export it again."],
    },
}


def _apply(upload_id, name, reason, actor) -> bool:
    with transaction.atomic():
        # ``response`` is nullable (an outer join): PostgreSQL refuses FOR UPDATE on it, so lock only the upload row.
        upload = (
            DynamicFormUpload.objects.select_for_update(of=("self",))
            .select_related("form", "response")
            .get(pk=upload_id)
        )
        quarantined = upload.scan_status == ScanStatus.QUARANTINED
        if (name == "quarantine") == quarantined:
            return False
        upload.scan_status = ScanStatus.QUARANTINED if name == "quarantine" else ScanStatus.NOT_SCANNED
        upload.quarantine_reason = reason if name == "quarantine" else ""
        upload.save(update_fields=["scan_status", "quarantine_reason", "updated_at"])
        record(
            AuditAction.UPLOAD_QUARANTINED if name == "quarantine" else AuditAction.UPLOAD_RELEASED,
            actor=actor,
            form=upload.form,
            target_ref=upload.pk,
            details={"response": upload.response.number, "field": upload.field_id},
        )
    return True


def upload_action_view(model_admin, request, upload_id, name: str):
    require_admin(request)
    if request.method not in ("GET", "HEAD", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    upload = DynamicFormUpload.objects.select_related("form", "response").filter(pk=upload_id).first()
    if upload is None or upload.response_id is None:
        raise Http404("No such file.")
    require(request, upload.form, "view_responses")
    require(request, upload.form, "review_responses")
    back = response_change_url(upload.response_id)
    if request.method == "POST":
        reason = " ".join(request.POST.get("reason", "").split())[:REASON_LIMIT] or DEFAULT_REASON
        changed = _apply(upload.pk, name, reason, request.user)
        done = "quarantined" if name == "quarantine" else "released"
        messages.success(request, f"The file was {done}." if changed else f"The file was already {done}.")
        return HttpResponseRedirect(back)
    page = dict(PAGES[name])
    page["facts"] = [
        ("File", upload.original_name or "file"),
        ("Response", f"#{upload.response.number}" if upload.response.number else "Draft"),
        ("Now", upload.get_scan_status_display()),
    ]
    return confirm_page(request, model_admin, upload.response, cancel_url=back, reason_limit=REASON_LIMIT, **page)
