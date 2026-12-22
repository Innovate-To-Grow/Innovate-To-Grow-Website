"""``create_record`` and ``update_record``: the admin's add and change forms, driven with JSON values."""

from apps.core.services.db_tools.safe_orm import json_safe, record_repr

from ...core import WRITE, Tool, ToolError, register
from ...core.admin_request import collected_messages, require_permission
from ..bridge.fields import field_value, safe_field_map
from ..bridge.guard import dict_arg, guarded
from ..bridge.lookup import MODEL_PARAM, PK_PARAM, load_object, open_admin, pk_arg
from ..bridge.serialize import admin_url, record_data
from ..catalog.notes import write_note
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
# D-1: the change page's inline tables, written in the same save (``inlines.plan``).
INLINES_PARAM = {
    "type": "object",
    "description": (
        "Optional inline rows to write in the same save, as the change page's inline tables do (describe_model "
        "lists a model's inlines, their fields and what you may do). Keys are the inline's model label, e.g. "
        '"event.Ticket"; each value is a list of row operations: {"values": {...}} adds a row, {"pk": ..., '
        '"values": {...}} changes one (get_record lists the rows and pks), {"pk": ..., "delete": true} deletes one '
        "(full access and an Admin's approval). Values use the same JSON as 'values'. Rows you do not name stay as "
        "they are."
    ),
    "additionalProperties": {
        "type": "array",
        "minItems": 1,
        "items": {
            "type": "object",
            "properties": {
                "pk": {"type": "string", "description": "The row to change or delete; leave out to add a row."},
                "values": {"type": "object", "description": "Field name → value for the row."},
                "delete": {"type": "boolean", "description": "true deletes the row named by pk."},
            },
            "additionalProperties": False,
        },
    },
}


@guarded
def create_record(ctx, arguments: dict) -> dict:
    model, model_admin, request = open_admin(ctx, arguments, write=True)
    require_permission(model_admin, request, "add")
    values, form = check_values(model, model_admin, request, None, dict_arg(arguments, "values", required=True))
    missing = missing_required(form.fields, values, model)
    if missing:
        raise ToolError(f"Missing required fields: {', '.join(missing)}.")
    pending = snapshot.begin(ctx, "create", model, [])
    obj, request = save_through_admin(ctx, model_admin, None, values, form, arguments.get("inlines"))
    children = snapshot.inline_models(model_admin, request, obj)
    snapshot.finish(
        ctx, pending, snapshot.fresh_rows([obj], children), object_pk=str(obj.pk), object_repr=record_repr(obj)
    )
    return _result(obj, request, created=True)


@guarded
def update_record(ctx, arguments: dict) -> dict:
    model, model_admin, request = open_admin(ctx, arguments, write=True)
    require_permission(model_admin, request, "change")
    obj = load_object(model_admin, request, pk_arg(arguments), permission="change")
    inlines = arguments.get("inlines")
    values = dict_arg(arguments, "values", required=not inlines)
    values, form = check_values(model, model_admin, request, obj, values, inlines=inlines)
    _check_expected(obj, dict_arg(arguments, "expected"))
    children = snapshot.inline_models(model_admin, request, obj)
    pending = snapshot.begin(
        ctx, "update", model, snapshot.with_children([obj], children), object_pk=obj.pk, object_repr=record_repr(obj)
    )
    obj, request = save_through_admin(ctx, model_admin, obj, values, form, inlines)
    snapshot.finish(ctx, pending, snapshot.fresh_rows([obj], children), object_repr=record_repr(obj))
    return _result(obj, request, created=False)


def _check_expected(obj, expected: dict) -> None:
    """Refuse when a field no longer holds the value the AI read (someone changed the record meanwhile)."""
    fields = safe_field_map(type(obj))
    for name, value in expected.items():
        field = fields.get(name)
        if field is None:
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
        "record": record_data(obj),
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
        "person adding it. Read describe_model first for the fields, formats and required ones. Pass inlines to add "
        "inline rows (an event's ticket types and questions, a sponsor's years and spellings, ...) in the same save. "
        "Returns the new pk, the saved fields, a link and the admin's messages (one names the inline rows added)."
    ),
    handler=create_record,
    input_schema={
        "properties": {"model": MODEL_PARAM, "values": VALUES_PARAM, "inlines": INLINES_PARAM},
        "required": ["model", "values"],
    },
    access=WRITE,
    destructive=False,
)

UPDATE_RECORD = Tool(
    name="update_record",
    title="Update an admin record",
    description=(
        "Change fields of a record through its I2G Admin change form (same validation, save logic and history as "
        "a person). Only the fields in values change. Pass inlines to add, change or delete the record's inline rows "
        "(ticket types, questions, sponsor years, agenda items, ...) in the same save, with or without values; "
        "deleting a row needs full access and an Admin's approval. Pass expected (field → value you read) to refuse "
        "the update when someone changed those fields meanwhile."
    ),
    handler=with_feed_note(update_record),
    input_schema={
        "properties": {
            "model": MODEL_PARAM,
            "pk": PK_PARAM,
            "values": VALUES_PARAM,
            "inlines": INLINES_PARAM,
            "expected": {
                "type": "object",
                "description": "Optional field → value the record must still hold (as get_record showed it).",
            },
        },
        "required": ["model", "pk"],
    },
    access=WRITE,
)

register(CREATE_RECORD, UPDATE_RECORD)
