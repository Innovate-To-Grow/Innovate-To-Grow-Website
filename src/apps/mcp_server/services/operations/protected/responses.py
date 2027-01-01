"""Submission reviews, audited deletion and upload moderation."""

import uuid

from apps.dynamic_forms.admin.attachments import attachment_view, sign_download
from apps.dynamic_forms.admin.common import require
from apps.dynamic_forms.admin.responses import deletion, detail
from apps.dynamic_forms.services.uploads.access.download import can_download, get_upload
from apps.dynamic_forms.services.uploads.access.moderation import moderate_upload, moderation_reason

from ...tools.admin.bridge.serialize import admin_url
from ...tools.admin.related.selection import selected_rows
from ...tools.core import ToolError
from ...tools.core.admin_request import build_admin_request
from ..files.exports import DOWNLOADS, download_plan
from ..framework.registry import PK, PKS, TEXT, Plan, register_operation

RESPONSE = "dynamic_forms.DynamicFormResponse"
PREFIX = "dynamic_forms_dynamicformresponse_"


@register_operation(
    "forms.answers",
    "Inspect a submitted response without minting attachment links.",
    RESPONSE,
    fields={"pk": PK},
    read=True,
    permission="view",
    routes=(PREFIX + "attachment",),
)
def answers(inv):
    inv.ctx.count_rows(1)
    return Plan(
        {
            "answers": detail.answer_rows(inv.request, inv.obj, include_downloads=False),
            "uploads": [
                {"id": str(f.pk), "file": f.original_name, "status": f.scan_status} for f in inv.obj.uploads.all()
            ],
            "admin_url": admin_url(inv.obj),
            "download": "Sign in and open the response. Downloads require the download_files grant.",
        }
    )


@register_operation(
    "forms.download_upload",
    "Download one current attachment after Admin approval, without creating an export archive.",
    RESPONSE,
    fields={"upload_id": PK},
    permission="view",
    routes=(PREFIX + "attachment",),
)
def download_upload(inv):
    try:
        upload_id = uuid.UUID(inv.params["upload_id"])
    except ValueError as exc:
        raise ToolError("Provide a valid upload ID.") from exc
    upload = get_upload(upload_id)
    if upload is None or upload.response is None or upload.form_id != upload.response.form_id:
        raise ToolError("This attachment is unavailable.")
    if not inv.ma.has_view_or_change_permission(inv.request, upload.response):
        raise ToolError("This attachment is unavailable.")
    if not can_download(upload, user=inv.ctx.user):
        raise ToolError("This attachment is unavailable.")
    inv.ctx.bind_rows([upload.response, upload])

    def render():
        request = build_admin_request(inv.ctx, method="GET")
        request.GET["t"] = sign_download(upload, inv.ctx.user)
        return attachment_view(request, upload.pk)

    preview = {
        "upload_id": str(upload.pk),
        "response_id": str(upload.response_id),
        "name": upload.original_name,
        "size": upload.size,
        "content_type": upload.content_type,
    }
    return download_plan(inv, preview, render)


DOWNLOADS.add("forms.download_upload")


@register_operation(
    "forms.moderate",
    "Quarantine or release one file belonging to a response.",
    RESPONSE,
    fields={"pk": PK, "upload_id": PK, "action": {"enum": ["quarantine", "release"]}, "reason": TEXT},
    optional=("reason",),
    routes=(PREFIX + "upload_quarantine", PREFIX + "upload_release"),
)
def moderate(inv):
    require(inv.request, inv.obj.form, "view_responses")
    require(inv.request, inv.obj.form, "review_responses")
    upload = inv.obj.uploads.filter(pk=inv.params["upload_id"], form=inv.obj.form).first()
    if not upload:
        raise ToolError("No such file on this response.")
    reason = moderation_reason(inv.params.get("reason", ""))
    inv.ctx.bind_rows([upload])

    def commit():
        return {"changed": moderate_upload(upload.pk, inv.params["action"], reason, inv.ctx.user)}

    return Plan({"file": upload.original_name, "status": upload.scan_status, "reason": reason}, commit)


@register_operation(
    "forms.delete_responses",
    "Delete responses, revisions and uploaded files permanently.",
    RESPONSE,
    fields={"pks": PKS},
    actions=("delete_selected_responses",),
    permission="delete",
)
def delete_responses(inv):
    pks, qs = selected_rows(inv.ma, inv.request, inv.params["pks"], permission="delete")
    counts = deletion.counts(pks)
    inv.ctx.bind_rows(qs, counts=counts)

    def commit():
        count, files = deletion.delete_responses(qs, inv.ctx.user)
        return {"deleted": count, "files": files}

    return Plan(counts, commit)
