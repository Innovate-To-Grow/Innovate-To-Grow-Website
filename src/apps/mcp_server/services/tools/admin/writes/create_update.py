"""``create_record`` and ``update_record``: the admin's add and change forms, driven with JSON values."""

from apps.core.services.db_tools.safe_orm import json_safe, record_repr

from ...core import WRITE, Tool, ToolError, register
from ...core.admin_request import collected_messages, model_admin_for, require_permission
from ...members import admin_accounts
from ..bridge.fields import field_value, safe_field_map
from ..bridge.guard import dict_arg, guarded
from ..bridge.lookup import MODEL_PARAM, PK_PARAM, load_object, open_admin, pk_arg
from ..bridge.serialize import admin_url, inline_data, record_data
from ..catalog.notes import write_note
from ..related.formsets import INLINE_PARAM, edits
from ..related.visibility import visible_columns
from . import snapshot
from .feed_note import with_feed_note
from .save import check_values, missing_required, save_through_admin

VALUES_PARAM = {
    "type": "object",
    "description": (
        "Field name → value, using the admin form's fields (describe_model). JSON types: true/false for "
        "checkboxes, a pk for a related record, a list of pks for many-to-many, ISO 8601 for dates and datetimes, "
        "any JSON for JSON fields. Only the fields you pass are changed; the others keep their current values."
    ),
}


@guarded
def create_record(ctx, arguments: dict) -> dict:
    model, model_admin, request = open_admin(ctx, arguments, write=True)
    require_permission(model_admin, request, "add")
    inlines = edits(arguments)
    values, form = check_values(
        model, model_admin, request, None, dict_arg(arguments, "values", required=True), allow_empty=bool(inlines)
    )
    missing = missing_required(form.fields, values, model)
    if missing:
        raise ToolError(f"Missing required fields: {', '.join(missing)}.")
    pending = snapshot.begin(ctx, "create", model, [])
    obj, request = save_through_admin(ctx, model_admin, None, values, form, inlines=inlines)
    children = snapshot.inline_models(model_admin, request, obj)
    snapshot.finish(
        ctx, pending, snapshot.fresh_rows([obj], children), object_pk=str(obj.pk), object_repr=record_repr(obj)
    )
    result = _result(obj, request, created=True)
    if inlines:
        obj.refresh_from_db()
        result["inlines"] = inline_data(model_admin, request, obj)
    return result


@guarded
def update_record(ctx, arguments: dict) -> dict:
    model, model_admin, request = open_admin(ctx, arguments, write=True)
    require_permission(model_admin, request, "change")
    obj = load_object(model_admin, request, pk_arg(arguments), permission="change")
    inlines = edits(arguments)
    values, form = check_values(
        model, model_admin, request, obj, dict_arg(arguments, "values", required=not inlines), allow_empty=bool(inlines)
    )
    if values.get("is_active") is False:
        admin_accounts.refuse_admins(model, [obj.pk])
    _check_expected(obj, dict_arg(arguments, "expected"), model_admin, request)
    children = snapshot.inline_models(model_admin, request, obj)
    rows = snapshot.with_children([obj], children)
    ctx.bind_rows(rows)
    pending = snapshot.begin(ctx, "update", model, rows, object_pk=obj.pk, object_repr=record_repr(obj))
    obj, request = save_through_admin(ctx, model_admin, obj, values, form, inlines=inlines)
    snapshot.finish(ctx, pending, snapshot.fresh_rows([obj], children), object_repr=record_repr(obj))
    result = _result(obj, request, created=False)
    if inlines:
        obj.refresh_from_db()
        result["inlines"] = inline_data(model_admin, request, obj)
    return result


def _check_expected(obj, expected: dict, model_admin, request) -> None:
    """Refuse when a field no longer holds the value the AI read (someone changed the record meanwhile)."""
    fields = safe_field_map(type(obj))
    for name, value in expected.items():
        field = fields.get(name)
        if field is None or field.attname not in visible_columns(model_admin, request, obj):
            raise ToolError(f"'expected' names '{name}', which is not a readable field.")
        current = field_value(obj, field)
        if current != json_safe(value) and str(current) != str(value):
            raise ToolError(
                f"The record changed since you read it: '{name}' is now {current!r}, not {value!r}. "
                "Read it again with get_record and decide with the user."
            )


def _result(obj, request, *, created: bool) -> dict:
    result = {
        "pk": str(obj.pk),
        "repr": record_repr(obj),
        "record": record_data(obj, model_admin_for(type(obj)), request),
        "admin_url": admin_url(obj),
        "messages": collected_messages(request),
    }
    note = write_note(obj, created=created)
    if note:
        result["note"] = note
    return result


CREATE_RECORD = Tool(
    name="create_record",
    title="Create an admin record",
    description=(
        "Create a record through its I2G Admin add form: the same validation, save logic and history entry as a "
        "person adding it. Read describe_model first. Supply nested rows via inlines. Uploads, inline deletions and "
        "publishing require full access and approval in I2G Admin."
    ),
    handler=create_record,
    input_schema={
        "properties": {"model": MODEL_PARAM, "values": VALUES_PARAM, "inlines": INLINE_PARAM},
        "required": ["model", "values"],
    },
    access=WRITE,
    open_world=True,
    destructive=False,
)

UPDATE_RECORD = Tool(
    name="update_record",
    title="Update an admin record",
    description=(
        "Change fields of a record through its I2G Admin change form (same validation, save logic and history as "
        "a person). Only the fields in values change. Pass expected (field → value you read) to refuse the update "
        "when someone changed those fields meanwhile. Supply values, inlines, or both."
    ),
    handler=with_feed_note(update_record),
    input_schema={
        "properties": {
            "model": MODEL_PARAM,
            "pk": PK_PARAM,
            "values": VALUES_PARAM,
            "inlines": INLINE_PARAM,
            "expected": {
                "type": "object",
                "description": "Optional field → value the record must still hold (as get_record showed it).",
            },
        },
        "required": ["model", "pk"],
    },
    access=WRITE,
    open_world=True,
)

register(CREATE_RECORD, UPDATE_RECORD)
