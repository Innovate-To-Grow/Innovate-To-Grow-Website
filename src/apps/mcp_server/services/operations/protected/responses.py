"""Submission reviews, audited deletion and upload moderation."""

from apps.dynamic_forms.admin.common import require
from apps.dynamic_forms.admin.responses import deletion, detail
from apps.dynamic_forms.services.uploads.access.moderation import moderate_upload, moderation_reason

from ...tools.admin.bridge.serialize import admin_url
from ...tools.admin.related.selection import selected_rows
from ...tools.core import ToolError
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
