"""The registration sheet editor. Backups and warnings are acknowledged only in the Admin decision form."""

from copy import copy

from apps.event.admin.registration_sheet.controls import save_sheet_settings
from apps.event.admin.registration_sheet.form import RegistrationSheetSyncForm, configuration_fingerprint
from apps.event.admin.registration_sheet.review import apply_reviewed_operation
from apps.event.models import RegistrationSheetSyncConfig
from apps.event.services import registration_sheet_sync as sync

from ...tools.admin.bridge.form_data import current_data, to_form_data
from ...tools.admin.catalog.form_fields import describe_form_field
from ...tools.core import PermissionDeniedError, ToolError
from ..framework.dispatch import messages
from ..framework.registry import PK, TEXT, VALUES, Plan, register_operation
from ..site.registration_preview import preview_details
from .forms import DELIVERY

EVENT = "event.Event"
CELL = {"type": "integer", "minimum": 1}
OFFSET = {"type": "integer", "minimum": 0}
ORDER = {"type": "array", "items": TEXT, "minItems": 1, "uniqueItems": True}


def config_for(inv):
    if not inv.ma.has_view_permission(inv.request, inv.obj):
        raise PermissionDeniedError("You cannot view this registration sheet.")
    config = RegistrationSheetSyncConfig.objects.filter(event=inv.obj).first() or RegistrationSheetSyncConfig(
        event=inv.obj
    )
    inv.ctx.bind_state(configuration_fingerprint(inv.obj, config))
    return config


def validated(inv, config):
    blank = RegistrationSheetSyncForm(event=inv.obj, config=config)
    values = inv.params.get("values", {})
    if any(k not in blank.fields or blank.fields[k].disabled for k in values):
        raise ToolError("Unknown or disabled field. See registration.sheet_preview.")
    data = current_data(blank, skip=values) | to_form_data(blank.fields, values)
    form = RegistrationSheetSyncForm(data, event=inv.obj, config=config)
    if not form.is_valid():
        raise ToolError(str(form.errors.get_json_data()))
    return form


def inspect_sheet(event, config, *, tabs=False, detail=False):
    try:
        data = sync.inspect_registration_sheet(event, config=config, include_tabs=tabs)
    except sync.RegistrationSyncError as exc:
        raise ToolError(
            "Cannot inspect this registration sheet. Check the saved connection and sheet permissions in Admin."
        ) from exc
    return (
        data
        if detail
        else {k: v for k, v in data.items() if k not in ("canvas", "legacy_matches", "stale_rows", "layout")}
    )


@register_operation(
    "registration.sheet_preview",
    "Inspect connection, column mappings and sync timing without saving. Reuse settings as values for registration.sheet_settings.",
    EVENT,
    fields={
        "pk": PK,
        "values": VALUES,
        "details": {"enum": ["canvas", "layout", "migration"]},
        "offset": OFFSET,
        "column_offset": OFFSET,
    },
    optional=("values", "details", "offset", "column_offset"),
    read=True,
    opt_ins=DELIVERY,
    routes=("event_event_sheet_sync_preview",),
)
def preview(inv):
    config = config_for(inv)
    event = copy(inv.obj)
    form = validated(inv, config)
    form.apply(event, config)
    if detail := inv.params.get("details"):
        if not event.registration_sheet_id:
            raise ToolError("Choose a spreadsheet connection before reading its preview details.")
        return Plan(preview_details(inv, inspect_sheet(event, config, detail=True), detail))
    editable = {name: field for name, field in form.fields.items() if not field.disabled}
    return Plan(
        {
            "fields": [describe_form_field(name, field) for name, field in editable.items()],
            "settings": {name: form.cleaned_data[name] for name in editable},
            "sheet": inspect_sheet(event, config, tabs=True) if event.registration_sheet_id else None,
        }
    )


@register_operation(
    "registration.sheet_settings",
    "Save registration sheet settings and schedule pending syncs.",
    EVENT,
    fields={"pk": PK, "values": VALUES},
    opt_ins=DELIVERY,
    routes=("event_event_sheet_sync",),
)
def settings(inv):
    config = config_for(inv)
    form = validated(inv, config)

    def commit():
        save_sheet_settings(inv.ma, inv.request, inv.obj, form)
        return {"saved": True}

    return Plan(
        {"event": inv.obj.name, "spreadsheet": form.cleaned_data["spreadsheet"], "changes": form.changed_data}, commit
    )


def review(event, config, action, params):
    if not event.registration_sheet_id:
        raise ToolError("Save a spreadsheet connection before continuing.")
    target = None
    if action == "move":
        row, col = params.get("row"), params.get("column")
        if not row or not col:
            raise ToolError("Specify a row and column for the move.")
        data = sync.review_table_move(event, to_row=row, to_column=col, config=config)
        target = [row, col, bool(data["warnings"])]
    elif action == "reorder":
        if not params.get("order"):
            raise ToolError("Choose an order of field keys.")
        data = sync.review_column_order(event, order=params["order"], config=config)
        target = [params["order"], bool(data["warnings"])]
    else:
        data = inspect_sheet(event, config)
        if action == "adoption" and (not data["requires_adoption"] or data["conflicts"]):
            raise ToolError("Legacy migration requires an unambiguous match preview.")
    if data.get("blockers"):
        raise ToolError(f"Blocked by the worksheet review: {data['blockers']}")
    return data, {"target": target, "fingerprint": data["fingerprint"]}


@register_operation(
    "registration.sheet_layout",
    "Back up and change the registration worksheet after reviewing its live revision.",
    EVENT,
    fields={
        "pk": PK,
        "action": {"enum": ["create", "rebuild", "adoption", "move", "reorder"]},
        "row": CELL,
        "column": CELL,
        "order": ORDER,
    },
    optional=("row", "column", "order"),
    opt_ins=DELIVERY,
    routes=("event_event_sheet_sync",),
)
def layout(inv):
    config = config_for(inv)
    action = inv.params["action"]
    try:
        data, reviewed = review(inv.obj, config, action, inv.params)
    except sync.RegistrationSyncError as exc:
        raise ToolError("Cannot review that change. Check the target and the worksheet in Admin.") from exc
    inv.ctx.bind_state(data)

    def commit():
        try:
            apply_reviewed_operation(inv.ma, inv.request, inv.obj, action, reviewed)
        except sync.RegistrationSyncError as exc:
            raise ToolError(
                "Sheet operation could not be verified. Check the sheet and backup before retrying."
            ) from exc
        return messages(inv.request)

    return Plan({"action": action, "event": inv.obj.name, "backup_required": True, **data}, commit)
