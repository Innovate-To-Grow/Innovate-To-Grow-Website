"""Inline metadata and the common administrative formset validation path."""

import json

from ...core import ToolError
from ..bridge.form_only import is_settable
from ..inlines.plan import SHAPE, plan_inlines

MAX_EDITS = 100
INLINE_PARAM = {
    "type": "object",
    "description": (
        "Optional inline rows to write in the same save, as the change page's inline tables do (describe_model "
        "lists a model's inlines, their fields and what you may do). Keys are the inline's model label, e.g. "
        '"event.Ticket"; each value is a list of row operations: {"values": {...}} adds a row, {"pk": ..., '
        '"values": {...}} changes one (get_record lists the rows and pks), {"pk": ..., "delete": true} deletes one '
        "(full access and an Admin's approval). Values use the same JSON as 'values'. Rows you do not name stay as "
        "they are."
    ),
    "minProperties": 1,
    "additionalProperties": {
        "type": "array",
        "minItems": 1,
        "maxItems": MAX_EDITS,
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


def edits(arguments):
    if "inlines" not in arguments:
        return {}
    groups = arguments["inlines"]
    if not isinstance(groups, dict) or not groups:
        raise ToolError(SHAPE)
    if sum(len(values) for values in groups.values() if isinstance(values, list)) > MAX_EDITS:
        raise ToolError(f"Supply at most {MAX_EDITS} inline changes.")
    return groups


def inline_permissions(inline, formset, request, parent):
    """The permission hooks alone may say yes even for a display-only inline."""
    editable = any(name != formset.fk.name and not field.disabled for name, field in formset.form.base_fields.items())
    return {
        "add": editable and formset.max_num != 0 and inline.has_add_permission(request, parent),
        "change": editable and inline.has_change_permission(request, parent),
        "delete": formset.can_delete and inline.has_delete_permission(request, parent),
    }


def inline_fields(cls, *, reviewed=()):
    """Model fields a reviewed parent workflow can edit, before per-instance controls disable more."""
    label = cls.model._meta.label
    return {
        name: field
        for name, field in cls.form.base_fields.items()
        if name not in {cls.fk.name, cls.model._meta.pk.name}
        and is_settable(cls.model, name)
        and not field.disabled
        and (not reviewed or name in reviewed.get(label, ()))
    }


def editable_fields(cls, instance=None, *, reviewed=()):
    """Initializers can disable individual fields, e.g. unverified numbers cannot be verified manually."""
    form = cls.form(instance=instance)
    return [
        key for key in inline_fields(cls, reviewed=reviewed) if key in form.fields and not form.fields[key].disabled
    ]


def validate_inlines(ma, request, instance, grouped, change, *, reviewed=()):
    """Use the same Admin POST, permissions, row validation and history for generic and dedicated tools."""
    written = plan_inlines(request, ma, instance, change, grouped or {}, reviewed=reviewed)
    for key, value in written.data.items():
        request.POST.setlist(key, [str(x) for x in value] if isinstance(value, list) else [str(value)])
    formsets = written.bind(ma, request, instance, change)
    if issues := written.errors():
        raise ToolError("I2G Admin refused the inline rows: " + json.dumps(issues, ensure_ascii=False))
    return written, formsets
