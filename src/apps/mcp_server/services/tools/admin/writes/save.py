"""Saving a record exactly as the admin's add/change form does, minus the browser.

The sequence mirrors ``ModelAdmin._changeform_view``: ``get_form`` → ``is_valid`` → ``save_form`` →
``save_model`` → ``save_related`` → ``construct_change_message`` → ``log_addition`` / ``log_change``. The whole
admin form is submitted, as a person submits the page: every field the AI did not name carries the value the page
shows (the record's on a change, the form's initial on an add), so a form-level ``clean``/``save`` that reads all
its fields (Site Settings folds its token fields into ``design_tokens``) keeps what the AI did not touch. Inlines
are not part of the form and stay untouched. Form-only fields that are not stored data are refused (``form_only``).
A destructive change (``gates``) stops after validation, before anything is saved, until an Admin approved the call.
"""

import json

from django.core.exceptions import NON_FIELD_ERRORS
from django.db import IntegrityError, transaction

from ...core import ToolError
from ...core.admin_request import build_admin_request
from ...members import admin_accounts
from ..bridge.fields import is_name_denied
from ..bridge.form_data import current_data, to_form_data
from ..bridge.form_only import check_form_only, is_hidden, is_settable, note_side_effects
from . import gates


def blank_form(model_admin, request, obj):
    """The admin's whole add/change form, unbound, as the page shows it before anyone types."""
    form_class = model_admin.get_form(request, obj, change=obj is not None)
    if obj is not None:
        return form_class(instance=obj)
    return form_class(initial=model_admin.get_changeform_initial_data(request))


def check_values(model, model_admin, request, obj, values: dict) -> tuple[dict, object]:
    """``(values, unbound form)`` with foreign keys renamed to their form names; ToolError for a field that is
    denied, read-only, a refused form-only field or not on the admin form (listing the ones that are)."""
    if not values:
        raise ToolError("'values' is empty: give at least one field to set (see describe_model).")
    form = blank_form(model_admin, request, obj)
    form_fields = form.fields
    readonly = {name for name in model_admin.get_readonly_fields(request, obj) if isinstance(name, str)}
    allowed = [name for name in form_fields if is_settable(model, name)]
    renamed = {}
    for name, value in values.items():
        name = _form_name(model, form_fields, name)
        if is_hidden(model, name, write=True):
            raise ToolError(f"'{name}' cannot be written over MCP.")
        if name in readonly:
            raise ToolError(f"'{name}' is read-only in I2G Admin.")
        if name not in form_fields:
            raise ToolError(f"'{name}' is not on the admin form. Fields you can set: {', '.join(allowed)}.")
        check_form_only(model, model_admin, request, name)
        renamed[name] = value
    return renamed, form


def _form_name(model, form_fields, name: str) -> str:
    """``semester_id`` → ``semester``: records show foreign keys by attname, forms by field name."""
    if name in form_fields:
        return name
    for field in model._meta.fields:
        if getattr(field, "attname", None) == name and field.name in form_fields:
            return field.name
    return name


def missing_required(form_fields: dict, values: dict, model) -> list[str]:
    """Required add-form fields with no value and no default (the model would refuse to save without them)."""
    return [
        name
        for name, field in form_fields.items()
        if field.required and field.initial is None and name not in values and not is_name_denied(model, name)
    ]


def save_through_admin(ctx, model_admin, obj, values: dict, blank):
    """Validate and save ``values`` through the admin's whole form (``blank``, from ``check_values``, supplies every
    other field's current value); returns ``(saved object, request)``."""
    change = obj is not None
    data = current_data(blank, skip=values)
    data.update(to_form_data(blank.fields, values))
    note_side_effects(ctx, model_admin.model, values)
    request = build_admin_request(ctx, data=data)
    form_class = model_admin.get_form(request, obj, change=change)
    form = form_class(request.POST, request.FILES, instance=obj)
    before = gates.before_values(model_admin.model, obj)
    if not form.is_valid():
        raise ToolError("I2G Admin refused the values: " + json.dumps(form_errors(form), ensure_ascii=False))
    if change:
        admin_accounts.refuse_deactivation(model_admin.model, before, form.instance)
    gates.require_approval(ctx, model_admin.model, before, form.instance, created=not change)
    try:
        with transaction.atomic():
            saved = model_admin.save_form(request, form, change=change)
            model_admin.save_model(request, saved, form, change)
            model_admin.save_related(request, form, [], change)
            message = model_admin.construct_change_message(request, form, [], add=not change)
            if change:
                model_admin.log_change(request, saved, message)
            else:
                model_admin.log_addition(request, saved, message)
    except IntegrityError as exc:
        raise ToolError(f"The database refused the change (a duplicate or a missing required value): {exc}") from exc
    return saved, request


def form_errors(form) -> dict:
    """Form errors as ``{field: [messages]}`` with ``non_field_errors`` for whole-form ones."""
    errors = {}
    for name, messages in form.errors.items():
        errors["non_field_errors" if name == NON_FIELD_ERRORS else name] = [str(m) for m in messages]
    return errors
