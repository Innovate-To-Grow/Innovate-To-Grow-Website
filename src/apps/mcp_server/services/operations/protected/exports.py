"""Prepare private exports of every submitted response, a filtered changelist or explicit selections."""

import json

from apps.dynamic_forms.admin.exports import forms, views
from apps.dynamic_forms.admin.responses.actions import filter_summary
from apps.dynamic_forms.services.exports.requests import status_payload
from apps.dynamic_forms.services.exports.requests.access import require_export_capabilities
from apps.dynamic_forms.services.exports.requests.frozen import freeze_response_ids

from ...tools.admin.bridge.serialize import admin_url
from ...tools.admin.records.admin_filters import SELECTION_FILTERS
from ...tools.admin.related.selection import selected_rows
from ...tools.core import ToolError
from ...tools.core.admin_request import build_admin_request, require_permission
from ..files.exports import DOWNLOADS, download_plan
from ..framework.registry import PK, PKS, Plan, register_operation
from .records import columns, search
from .responses import RESPONSE

EXPORT = "dynamic_forms.DynamicFormExport"
EXPORT_PREFIX = "dynamic_forms_dynamicformexport_"
DOWNLOAD_OPERATION = "forms.download_export"


def selection_scope(inv):
    if SELECTION_FILTERS.keys() & inv.params.keys():
        if "pks" in inv.params:
            raise ToolError("Choose either pks or changelist filters, not both.")
        return "filtered"
    return "selected" if "pks" in inv.params else "all"


def filter_info(inv):
    # Only summarize filter presence and the sidebar labels Admin records. Never put a search term into an export.
    query = inv.request.GET
    query["form__id__exact"] = inv.params["form"]
    if "query" in inv.params:
        query["q"] = "applied"
    for key, value in inv.params.get("filters", {}).items():
        query[{"reviewed": "reviewed__exact"}.get(key, key)] = str(value)
    query.update(inv.params.get("admin_filters", {}))
    return filter_summary(inv.request, search=True)


def selected_ids(inv, chosen, scope):
    if scope == "all":
        return []
    if "export_responses" not in inv.ma.get_actions(inv.request):
        raise ToolError("Export is unavailable.")
    if scope == "selected":
        selected_rows(inv.ma, inv.request, inv.params["pks"], permission="view")
        return inv.params["pks"]
    qs = search(inv, set(columns(inv.ma.model))).filter(form=chosen, status="submitted")
    ids = [str(pk) for pk in qs.values_list("pk", flat=True)[: forms.MAX_RESPONSE_IDS + 1]]
    if len(ids) > forms.MAX_RESPONSE_IDS:
        raise ToolError(forms.TOO_MANY_IDS)
    return ids


@register_operation(
    "forms.export",
    "Prepare a private export of one form's submitted responses. Use pks, .records filters, or neither for all.",
    RESPONSE,
    fields={"form": PK, "format": {"enum": list(forms.ExportFormat.values)}, "pks": PKS, **SELECTION_FILTERS},
    optional=("pks", *SELECTION_FILTERS),
    permission="view",
    actions=("export_responses",),
    routes=(EXPORT_PREFIX + "request",),
)
def export(inv):
    scope = selection_scope(inv)
    data = {"form": inv.params["form"], "scope": scope, "format": inv.params["format"]}
    summary = filter_info(inv) if scope == "filtered" else {}
    form = forms.ExportRequestForm({**data, "filter_summary": json.dumps(summary)}, user=inv.ctx.user)
    if not form.is_valid():
        raise ToolError(str(form.errors.get_json_data()))
    chosen = form.cleaned_data["form"]
    require_export_capabilities(inv.ctx.user, chosen, data["format"])
    pks = selected_ids(inv, chosen, scope)
    ids = freeze_response_ids(chosen, scope, pks)
    rows = inv.ma.get_queryset(inv.request).filter(pk__in=ids)
    if len(rows) != len(ids) or (pks and len(ids) != len(pks)):
        raise ToolError("Select submitted responses from one form.")
    for obj in rows:
        require_permission(inv.ma, inv.request, "view", obj)
    inv.ctx.bind_rows(rows)

    def commit():
        obj = form.start(inv.ctx.user, pks, reviewed_ids=ids)
        return {"export_id": str(obj.pk), "admin_url": admin_url(obj)}

    return Plan({"count": len(ids), "filter_summary": summary, **data}, commit)


@register_operation(
    "forms.export_status",
    "Check the private export status and whether it is ready to download.",
    EXPORT,
    fields={"pk": PK},
    permission="view",
    read=True,
    routes=(EXPORT_PREFIX + "status",),
)
def status(inv):
    inv.ctx.count_rows(1)
    return Plan(
        {
            **status_payload(inv.obj),
            "can_download": views.can_download(inv.obj, inv.ctx.user),
            "admin_url": admin_url(inv.obj),
        }
    )


@register_operation(
    DOWNLOAD_OPERATION,
    "Deliver a completed private form export after Admin approval.",
    EXPORT,
    fields={"pk": PK},
    permission="view",
    routes=(EXPORT_PREFIX + "download",),
)
def download(inv):
    if not views.can_download(inv.obj, inv.ctx.user):
        raise ToolError("This export is unavailable, incomplete, or expired.")

    def render():
        request = build_admin_request(inv.ctx, method="GET")
        return views.download_view(request, inv.obj.pk)

    preview = {
        "export_id": str(inv.obj.pk),
        "format": inv.obj.format,
        "filename": inv.obj.filename,
        "size": inv.obj.size,
        "responses": inv.obj.total,
    }
    return download_plan(inv, preview, render)


DOWNLOADS.add(DOWNLOAD_OPERATION)


@register_operation(
    "forms.retry_export",
    "Retry your own export.",
    EXPORT,
    permission="view",
    fields={"pk": PK},
    routes=(EXPORT_PREFIX + "retry",),
)
def retry(inv):
    def commit():
        views.retry_export(inv.obj, actor=inv.ctx.user)
        return {"retried": True}

    return Plan({"status": inv.obj.status}, commit)


@register_operation(
    "forms.delete_export",
    "Delete your export and its stored file.",
    EXPORT,
    permission="view",
    fields={"pk": PK},
    authorize=lambda ma, request, obj: require_permission(ma, request, "delete", obj),
)
def remove(inv):

    def commit():
        views.delete_export(inv.obj, actor=inv.ctx.user)
        return {"deleted": True}

    return Plan({"status": inv.obj.status}, commit)
