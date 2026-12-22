"""Changelist editing uses the actual ModelAdmin formset (including any custom clean and validation)."""

from django.contrib import admin
from django.forms.formsets import all_valid

from ...tools.admin.bridge.form_data import current_data, to_form_data
from ...tools.admin.bridge.form_only import is_settable
from ...tools.admin.related.selection import selected_rows
from ...tools.admin.writes.save import commit_form
from ...tools.core import ToolError
from ..framework.dispatch import messages
from ..framework.registry import OPERATIONS, PK, VALUES, Plan, register_operation

ROW = {
    "type": "object",
    "properties": {"pk": PK, "values": VALUES},
    "required": ["pk", "values"],
    "additionalProperties": False,
}


def register_bulk():
    for model, ma in admin.site._registry.items():
        name = model._meta.label + ".list_edit"
        if ma.list_editable and name not in OPERATIONS:
            register_operation(
                name,
                f"Edit {', '.join(ma.list_editable)} in the changelist.",
                model._meta.label,
                fields={"rows": {"type": "array", "minItems": 1, "maxItems": 100, "items": ROW}},
            )(change_list)


def change_list(inv):
    ma, request = inv.ma, inv.request
    patches = {row["pk"]: row["values"] for row in inv.params["rows"]}
    _, query = selected_rows(ma, request, list(patches))
    if len(query) != len(inv.params["rows"]):
        raise ToolError("Give each row once, with its exact primary key.")
    inv.ctx.bind_rows(query)
    cls = ma.get_changelist_formset(request)
    blank = cls(queryset=query)
    prefix = blank.prefix
    request.POST["_save"] = "Save"
    request.POST[f"{prefix}-TOTAL_FORMS"] = str(len(query))
    request.POST[f"{prefix}-INITIAL_FORMS"] = str(len(query))
    for index, form in enumerate(blank.forms):
        values = patches.get(str(form.instance.pk))
        if not values or any(
            name not in ma.list_editable
            or not is_settable(ma.model, name)
            or name not in form.fields
            or form.fields[name].disabled
            for name in values
        ):
            raise ToolError("Supply the exact pk and only fields editable on the changelist.")
        pk_field = ma.model._meta.pk.name
        data = current_data(form, skip={*values, pk_field}) | to_form_data(form.fields, values)
        data[pk_field] = str(form.instance.pk)
        for key, value in data.items():
            request.POST.setlist(
                f"{prefix}-{index}-{key}", [str(v) for v in value] if isinstance(value, list) else [str(value)]
            )
    bound = cls(request.POST, request.FILES, queryset=query)
    if not all_valid([bound]):
        raise ToolError(f"Changelist refused edits: {bound.errors} {bound.non_form_errors()}")
    changed = [form for form in bound if form.has_changed()]

    def commit():
        for form in changed:
            commit_form(ma, request, form, [], True)
        return {"changed": len(changed), **messages(request)}

    return Plan({"changes": [{"pk": str(f.instance.pk), "fields": f.changed_data} for f in changed]}, commit)
