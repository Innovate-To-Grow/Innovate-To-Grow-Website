"""Saving a record exactly as the admin's add/change form does, minus the browser.

The sequence mirrors ``ModelAdmin._changeform_view``: ``get_form`` → ``is_valid`` → ``save_form`` →
``save_model`` → ``save_related`` → ``construct_change_message`` → ``log_addition`` / ``log_change``. The whole
admin form is submitted, as a person submits the page: every field the AI did not name carries the value the page
shows (the record's on a change, the form's initial on an add), so a form-level ``clean``/``save`` that reads all
its fields (Site Settings folds its token fields into ``design_tokens``) keeps what the AI did not touch. The inlines
the call names (``inlines``, D-1) are submitted as their tables would be and saved by ``save_related`` with the
record; the others stay untouched. Form-only fields that are not stored data are refused (``form_only``).
A destructive change (``gates``, or deleting an inline row) stops after validation, before anything is saved, until
an Admin approved the call. A save that starts an outbound sync says so (``write_syncs``, D-8).
"""

import json

from django.db import IntegrityError, transaction

from apps.core.services.db_tools.safe_orm import record_repr

from ...core import ToolError
from ...core.admin_request import build_admin_request
from ...members import admin_accounts
from ...sheets import write_syncs
from ..bridge.fields import is_name_denied
from ..bridge.form_data import current_data, form_errors, form_name, to_form_data
from ..bridge.form_only import check_form_only, is_hidden, is_settable, note_side_effects
from ..inlines.plan import plan_inlines
from . import gates


def blank_form(model_admin, request, obj):
    """The admin's whole add/change form, unbound, as the page shows it before anyone types."""
    form_class = model_admin.get_form(request, obj, change=obj is not None)
    if obj is not None:
        return form_class(instance=obj)
    return form_class(initial=model_admin.get_changeform_initial_data(request))


def check_values(model, model_admin, request, obj, values: dict, *, inlines=None) -> tuple[dict, object]:
    """``(values, unbound form)`` with foreign keys renamed to their form names; ToolError for a field that is
    denied, read-only, a refused form-only field or not on the admin form (listing the ones that are). ``values``
    may be empty only when the call writes inline rows."""
    if not values and not inlines:
        raise ToolError("'values' is empty: give at least one field to set (see describe_model).")
    form = blank_form(model_admin, request, obj)
    form_fields = form.fields
    readonly = {name for name in model_admin.get_readonly_fields(request, obj) if isinstance(name, str)}
    allowed = [name for name in form_fields if is_settable(model, name)]
    renamed = {}
    for name, value in values.items():
        name = form_name(model, form_fields, name)
        if is_hidden(model, name, write=True):
            raise ToolError(f"'{name}' cannot be written over MCP.")
        if name in readonly:
            raise ToolError(f"'{name}' is read-only in I2G Admin.")
        if name not in form_fields:
            raise ToolError(f"'{name}' is not on the admin form. Fields you can set: {', '.join(allowed)}.")
        check_form_only(model, model_admin, request, name)
        renamed[name] = value
    return renamed, form


def missing_required(form_fields: dict, values: dict, model) -> list[str]:
    """Required add-form fields with no value and no default (the model would refuse to save without them)."""
    return [
        name
        for name, field in form_fields.items()
        if field.required and field.initial is None and name not in values and not is_name_denied(model, name)
    ]


def save_through_admin(ctx, model_admin, obj, values: dict, blank, inlines=None):
    """Validate and save ``values`` through the admin's whole form (``blank``, from ``check_values``, supplies every
    other field's current value), with the inline rows ``inlines`` names (``inlines.plan``); returns ``(saved
    object, request)``."""
    change = obj is not None
    model = model_admin.model
    written = None if inlines is None or inlines == {} else plan_inlines(ctx, model_admin, obj, inlines)
    data = current_data(blank, skip=values)
    data.update(to_form_data(blank.fields, values))
    data.update(written.data if written else {})
    note_side_effects(ctx, model, values)
    request = build_admin_request(ctx, data=data)
    form_class = model_admin.get_form(request, obj, change=change)
    form = form_class(request.POST, request.FILES, instance=obj)
    formsets = written.bind(model_admin, request, form.instance, change) if written else []
    before = gates.before_values(model, obj)
    _validate(form, written)
    if change:
        admin_accounts.refuse_deactivation(model, before, form.instance)
    require_approval(ctx, model, before, form.instance, created=not change, written=written)
    try:
        with transaction.atomic():
            saved = model_admin.save_form(request, form, change=change)
            model_admin.save_model(request, saved, form, change)
            model_admin.save_related(request, form, formsets, change)
            message = model_admin.construct_change_message(request, form, formsets, add=not change)
            if change:
                model_admin.log_change(request, saved, message)
            else:
                model_admin.log_addition(request, saved, message)
    except IntegrityError as exc:
        raise ToolError(f"The database refused the change (a duplicate or a missing required value): {exc}") from exc
    rows = [saved, *(written.report(request) if written else [])]
    write_syncs.note_write_syncs(ctx, request, rows, was_live=bool(before.get("is_active")))
    return saved, request


def _validate(form, written) -> None:
    """Refuse with the admin's errors when the form or a submitted inline table does not validate."""
    refusals = []
    if not form.is_valid():
        refusals.append("I2G Admin refused the values: " + json.dumps(form_errors(form), ensure_ascii=False))
    inline_errors = written.errors() if written else {}
    if inline_errors:
        refusals.append("I2G Admin refused the inline rows: " + json.dumps(inline_errors, ensure_ascii=False))
    if refusals:
        raise ToolError(" ".join(refusals))


def require_approval(ctx, model, before: dict, instance, *, created: bool, written=None) -> None:
    """``gates.require_approval``, plus the inline rows' destructive changes (a deleted row, a gated field) in the
    same request when the call writes inline rows: one approval covers everything the call changes."""
    row_hits = _row_hits(written.changes()) if written else []
    if not row_hits:
        gates.require_approval(ctx, model, before, instance, created=created)
        return
    hits = gates.tripped(model, before, instance, created=created)
    preview = {
        "action": f"{'Create' if created else 'Change'} {model._meta.verbose_name} {record_repr(instance)}",
        "model": model._meta.label,
        "pk": None if created else str(instance.pk),
        "changes": hits,
        "inline_changes": row_hits,
    }
    ctx.require_approval([f"{hit['reason']}." for hit in hits + row_hits], preview)


def _row_hits(changes) -> list[dict]:
    """The approval reasons of the inline rows: every row deleted, and every gate a new or changed row trips."""
    hits = []
    for change in changes:
        where = {"model": change.model._meta.label, "pk": change.pk}
        if change.kind == "delete":
            reason = f"Deletes the {change.model._meta.verbose_name} {record_repr(change.instance)}"
            hits.append({"reason": reason, **where})
            continue
        created = change.kind == "add"
        before = gates.before_values(change.model, None) if created else change.before
        hits += [{**hit, **where} for hit in gates.tripped(change.model, before, change.instance, created=created)]
    return hits
