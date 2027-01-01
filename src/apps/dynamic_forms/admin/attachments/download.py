"""Serve one response attachment to an Admin who holds ``download_files`` on its form.

The signed link must be fresh and made for this Admin; the upload service then re-checks the capability, that the
file belongs to a submitted response and that it is not quarantined. The file is always sent as a download
(``application/octet-stream``) unless ``?inline=1`` asks to view a file whose content really is a PDF, PNG or JPEG
image; either way the browser must not sniff it, cache it, run anything in it or send a referrer. Every download is
audited (``attachment_downloaded``, no file name or content in the event).
"""

from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404, HttpResponseNotAllowed
from django.utils.http import content_disposition_header

from ...constants import AuditAction
from ...models import DynamicFormUpload
from ...services.lifecycle import record
from ...services.uploads import open_upload_for_download
from ..common import require_admin
from .signing import check_download

FALLBACK_NAME = "attachment"
MISSING = "This file is missing from storage."
SIGNATURES = (
    (b"%PDF-", "application/pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
)


def sniff(handle) -> str:
    """The content type a file really has, for the few types shown inline ("" for anything else)."""
    head = handle.read(8)
    handle.seek(0)
    return next((kind for magic, kind in SIGNATURES if head.startswith(magic)), "")


def download_name(upload) -> str:
    name = " ".join(str(upload.original_name or "").split()).replace("/", "_").replace("\\", "_")
    return name[:200] or FALLBACK_NAME


def attachment_view(request, upload_id):
    require_admin(request)
    if request.method not in ("GET", "HEAD"):
        return HttpResponseNotAllowed(["GET"])
    upload = DynamicFormUpload.objects.select_related("form", "response").filter(pk=upload_id).first()
    if upload is None:
        raise Http404("No such file.")
    problem = check_download(request.GET.get("t"), upload, request.user)
    if problem:
        raise PermissionDenied(problem)
    try:
        handle = open_upload_for_download(upload, user=request.user)
    except (ValueError, OSError) as exc:
        raise Http404(MISSING) from exc
    inline_type = sniff(handle) if request.GET.get("inline") == "1" else ""
    record(
        AuditAction.ATTACHMENT_DOWNLOADED,
        actor=request.user,
        form=upload.form,
        target_ref=upload.pk,
        details={"response": upload.response.number, "field": upload.field_id, "size": upload.size},
    )
    response = FileResponse(handle, content_type=inline_type or "application/octet-stream")
    response["Content-Disposition"] = content_disposition_header(not inline_type, download_name(upload))
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    response["Content-Security-Policy"] = "sandbox; default-src 'none'"
    response["Referrer-Policy"] = "no-referrer"
    return response
