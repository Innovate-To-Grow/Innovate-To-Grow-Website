"""Register column-selectable exports for every DataExportMixin, plus the reviewed file actions."""

from django.contrib import admin
from django.urls import reverse

from apps.core.admin.mixins.data_export import DataExportMixin
from apps.event.admin.registration.checkin import checkin_export_response

from ...oauth.urls import issuer
from ...tools.admin.bridge.exposure import PRIVATE_LOGS
from ...tools.admin.bridge.fields import is_name_denied
from ...tools.core import ToolError
from ...tools.core.admin_request import require_permission
from ..framework.registry import PK, Plan, register_operation
from .selection import bind_values, export_selection, selection_fields

DOWNLOADS = set()
NO_EXPORT = {
    *PRIVATE_LOGS,
    "authn.MemberImportBatch",
    "dynamic_forms.DynamicForm",
    "dynamic_forms.DynamicFormAuditEvent",
    "dynamic_forms.DynamicFormExport",
    "dynamic_forms.DynamicFormResponse",
    "mcp_server.McpApproval",
    "mcp_server.McpConnection",
    "mcp_server.McpCallLog",
    "token_blacklist.OutstandingToken",
    "token_blacklist.BlacklistedToken",
}
SPECIFIC = {
    "members.excel": ("authn.Member", "export_members_to_excel", ("authn_member_export_excel",)),
    "members.vcard": ("authn.Member", "export_members_to_vcard", ()),
    "cms.export": ("cms.CMSPage", "export_pages", ("cms_cmspage_export",)),
}


def register_exports():
    """Called after admin autodiscovery. Never call a method named by the client."""
    for model, ma in admin.site._registry.items():
        if not isinstance(ma, DataExportMixin) or model._meta.label in NO_EXPORT:
            continue
        label = model._meta.label
        name = label + ".export"
        if name in DOWNLOADS:
            continue
        selection = selection_fields(label)
        fields = {
            **selection,
            "format": {"enum": ["xlsx", "json"]},
            "columns": {"type": "array", "minItems": 1, "items": {"enum": exportable(ma)}, "uniqueItems": True},
            "filename": {"type": "string", "maxLength": 90, "pattern": "^[A-Za-z0-9 _.-]+$"},
        }
        register_operation(
            name,
            f"Download {label} as Excel or JSON. Choose pks, all=true or changelist filters.",
            label,
            permission="view",
            fields=fields,
            optional=(*selection, "filename"),
            actions=("export_data",),
        )(export)
        DOWNLOADS.add(name)


def exportable(ma):
    return [
        name
        for name, _ in ma.get_export_fields()
        if not is_name_denied(ma.model, name)
        and name
        not in {
            "payload",
            "last_error",
            "raw_payload",
            "arguments",
            "preview",
            "dedupe_key",
            "graph_id",
            "access_key_id",
            "key_version_id",
            "key_hint",
            "phone_digest",
            "error_message",
            "sync_error",
            "edge_sync_error",
            "last_sync_errors",
            "change_message",
            "object_repr",
            "diagnostic_code",
        }
    ]


def download_plan(inv, preview, render):
    def commit():
        path = reverse("admin:mcp_server_download", args=[inv.ctx.call.pk])
        download = reverse("mcp_server:download", args=[inv.ctx.call.pk])
        return {
            "admin_url": issuer() + path,
            "download_url": issuer() + download,
            "execution_call_id": str(inv.ctx.call.pk),
            "next_step": "Use files.read_export or the download link within ten minutes on this OAuth connection.",
        }

    return Plan(preview, commit, render)


def export(inv):
    params = inv.params
    request, ma = inv.request, inv.ma
    action = SPECIFIC.get(inv.name, (None, "export_data"))[1]
    if action not in ma.get_actions(request):
        raise ToolError("Export is not available.")
    qs = export_selection(inv)
    for obj in qs:
        require_permission(ma, request, "view", obj)
    inv.ctx.bind_rows(qs)
    if action == "export_pages":
        inv.ctx.bind_rows(block for obj in qs for block in obj.blocks.all())
    if action.startswith("export_members"):
        inv.ctx.bind_rows(row for obj in qs for row in (*obj.contact_emails.all(), *obj.contact_phones.all()))
    if action == "export_data":
        if set(params["columns"]) - set(exportable(ma)):
            raise ToolError("Choose from the current export columns.")
        bind_values(inv, qs)
        request.POST.update(
            {"export_confirm": "1", "export_format": params["format"], "export_filename": params.get("filename", "")}
        )
        request.POST.setlist("export_fields", params["columns"])
    func = ma.get_actions(request)[action][0]
    return download_plan(inv, {"rows": len(qs), "action": action}, lambda: func(ma, request, qs))


for key, (model_label, action_name, routes) in SPECIFIC.items():
    selection = selection_fields(model_label)
    register_operation(
        key,
        "Download " + action_name.replace("_", " ") + ". Choose pks, all=true or changelist filters.",
        model_label,
        permission="view",
        fields=selection,
        optional=tuple(selection),
        actions=(action_name,),
        routes=routes,
    )(export)
    DOWNLOADS.add(key)


@register_operation(
    "checkin.export",
    "Download the check-in Excel workbook.",
    "event.CheckIn",
    fields={"pk": PK},
    permission="view",
    routes=("event_checkin_export",),
)
def checkin(inv):
    if not inv.ma.has_view_permission(inv.request):
        raise ToolError("Cannot export check-in records.")
    records = inv.obj.records.all()
    inv.ctx.bind_rows([*records, *(record.registration for record in records)])
    return download_plan(inv, {"station": inv.obj.name, "rows": len(records)}, lambda: checkin_export_response(inv.obj))


DOWNLOADS.add("checkin.export")
