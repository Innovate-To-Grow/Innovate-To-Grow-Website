"""The export's own admin endpoints: status JSON (polled), private download, retry and delete.

Only the requester ever sees an export (404 for anyone else). The download checks again that the requester still
holds the capabilities, and that the export completed and has not expired, then streams the private file with
download-only headers and audits it.
"""

import uuid

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404, HttpResponse, HttpResponseNotAllowed, HttpResponseRedirect, JsonResponse
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import formats, timezone

from ...constants import ExportFormat
from ...models import DynamicFormExport
from ...services.exports import (
    ExportGone,
    ExportNotFound,
    ExportNotReady,
    can_download,
    can_export_any,
    check_download,
    delete_export,
    record_download,
    retry_export,
    status_payload,
)
from .displays import export_url, selection_text

NO_STORE = "private, no-store"
CONTENT_TYPES = {
    ExportFormat.CSV: "text/csv; charset=utf-8",
    ExportFormat.XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ExportFormat.ATTACHMENTS_ZIP: "application/zip",
    ExportFormat.COMPLETE_ZIP: "application/zip",
}
NOT_READY = "This export is not ready yet."
GONE = "This export has expired or its file is no longer available. Request a new export."
DELETE_TEMPLATE = "admin/dynamic_forms/dynamicformexport/delete_confirmation.html"


def own_export(request, export_id) -> DynamicFormExport:
    """The requester's export ``export_id`` (404 for anyone else)."""
    try:
        export_id = uuid.UUID(str(export_id))
    except ValueError:
        raise Http404("No such export.")
    export = DynamicFormExport.objects.select_related("form").filter(pk=export_id).first()
    if export is None or export.requested_by_id is None or export.requested_by_id != request.user.pk:
        raise Http404("No such export.")
    return export


def _text(message: str, status: int) -> HttpResponse:
    response = HttpResponse(message, status=status, content_type="text/plain; charset=utf-8")
    response["Cache-Control"] = NO_STORE
    return response


def status_view(request, export_id):
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    export = own_export(request, export_id)
    if not can_export_any(request.user, export.form):
        raise Http404("No such export.")
    download_url = export_url("download", export) if can_download(export, request.user) else None
    payload = status_payload(export, download_url=download_url)
    if export.expires_at:
        payload["expires_display"] = formats.localize(timezone.template_localtime(export.expires_at))
    response = JsonResponse(payload)
    response["Cache-Control"] = NO_STORE
    return response


def download_view(request, export_id):
    if request.method != "GET":  # every download is audited; nothing else may fetch the file
        return HttpResponseNotAllowed(["GET"])
    try:
        export = own_export(request, export_id)
        check_download(export, request.user)
    except ExportNotFound:
        raise Http404("No such export.")
    except ExportNotReady:
        return _text(NOT_READY, 409)
    except ExportGone:
        return _text(GONE, 410)
    try:
        handle = export.file.open("rb")
    except FileNotFoundError:
        return _text(GONE, 410)
    record_download(export, actor=request.user)
    response = FileResponse(
        handle, as_attachment=True, filename=export.filename, content_type=CONTENT_TYPES[export.format]
    )
    response["Cache-Control"] = NO_STORE
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "sandbox; default-src 'none'"
    response["Referrer-Policy"] = "no-referrer"
    return response


def retry_view(request, export_id):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    export = own_export(request, export_id)
    try:
        retry_export(export, actor=request.user)
    except (PermissionDenied, ValueError) as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, "The export was queued again.")
    return HttpResponseRedirect(export_url("change", export))


def delete_view(model_admin, request, export_id):
    export = own_export(request, export_id)
    changelist = reverse(f"admin:{model_admin.opts.app_label}_{model_admin.opts.model_name}_changelist")
    if request.method == "POST":
        delete_export(export, actor=request.user)
        messages.success(request, "The export and its file were deleted.")
        return HttpResponseRedirect(changelist)
    context = {
        **model_admin.admin_site.each_context(request),
        "title": "Delete export",
        "opts": model_admin.opts,
        "original": export,
        "export": export,
        "selection": selection_text(export),
        "cancel_url": export_url("change", export),
    }
    return TemplateResponse(request, DELETE_TEMPLATE, context)
