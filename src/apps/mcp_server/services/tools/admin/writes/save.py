"""Saving a record exactly as the admin's add/change form does, minus the browser.

The sequence mirrors ``ModelAdmin._changeform_view``: ``get_form`` → ``is_valid`` → ``save_form`` →
``save_model`` → ``save_related`` → ``construct_change_message`` → ``log_addition`` / ``log_change``. The whole
admin form is submitted, as a person submits the page: every field the AI did not name carries the value the page
shows (the record's on a change, the form's initial on an add), so a form-level ``clean``/``save`` that reads all
its fields (Site Settings folds its token fields into ``design_tokens``) keeps what the AI did not touch. Inline
changes pass through the registered formsets. Form-only fields that are not stored data are refused (``form_only``).
A destructive change (``gates``) stops after validation, before anything is saved, until an Admin approved the call.
"""

import hashlib
import json

from django.db import IntegrityError, transaction

from apps.core.services.db_tools.safe_orm import record_repr

from ...core import ToolError
from ...core.admin_request import build_admin_request, require_permission
from ...members import admin_accounts
from ...sheets import write_syncs
from ..bridge.fields import is_name_denied
from ..bridge.form_data import current_data, form_errors, form_name, to_form_data
from ..bridge.form_only import check_form_only, is_hidden, is_settable, note_side_effects
from ..related.confirmation import confirmation, review_edits
from ..related.formsets import validate_inlines
from ..related.publication import affects_public
from ..related.uploads import is_upload, split_uploads
from . import gates


def blank_form(model_admin, request, obj):
    """The admin's whole add/change form, unbound, as the page shows it before anyone types."""
    form_class = model_admin.get_form(request, obj, change=obj is not None)
    if obj is not None:
        return form_class(instance=obj)
    return form_class(initial=model_admin.get_changeform_initial_data(request))


def check_values(model, model_admin, request, obj, values: dict, *, allow_empty=False) -> tuple[dict, object]:
    """``(values, unbound form)`` with foreign keys renamed to their form names; ToolError for a field that is
    denied, read-only, a refused form-only field or not on the admin form (listing the ones that are)."""
    if not values and not allow_empty:
        raise ToolError("'values' is empty: give at least one field to set (see describe_model).")
    form = blank_form(model_admin, request, obj)
    form_fields = form.fields
    readonly = {name for name in model_admin.get_readonly_fields(request, obj) if isinstance(name, str)}
    allowed = [name for name in form_fields if is_settable(model, name)]
    renamed = {}
    for name, value in values.items():
        name = form_name(model, form_fields, name)
        if is_hidden(model, name, write=True) and not is_upload(model, name):
            raise ToolError(f"'{name}' cannot be written over MCP.")
        if name in readonly:
            raise ToolError(f"'{name}' is read-only in I2G Admin.")
        if name not in form_fields:
            raise ToolError(f"'{name}' is not on the admin form. Fields you can set: {', '.join(allowed)}.")
        if form_fields[name].disabled or name in renamed:
            raise ToolError(f"'{name}' is disabled or specified more than once.")
        check_form_only(model, name)
        renamed[name] = value
    return renamed, form


def missing_required(form_fields: dict, values: dict, model) -> list[str]:
    """Required add-form fields with no value and no default (the model would refuse to save without them)."""
    return [
        name
        for name, field in form_fields.items()
        if field.required and field.initial is None and name not in values and not is_name_denied(model, name)
    ]


def save_through_admin(ctx, model_admin, obj, values: dict, blank, *, inlines=None):
    """Validate and save ``values`` through the admin's whole form (``blank``, from ``check_values``, supplies every
    other field's current value); returns ``(saved object, request)``."""
    change = obj is not None
    data = current_data(blank, skip=values)
    files, ordinary, clear = split_uploads(model_admin.model, blank, values)
    data.update(to_form_data(blank.fields, ordinary))
    data.update(clear)
    note_side_effects(ctx, model_admin.model, values)
    request = build_admin_request(ctx, data=data)
    request.FILES = files
    require_permission(model_admin, request, "change" if change else "add", obj)
    form_class = model_admin.get_form(request, obj, change=change)
    form = form_class(request.POST, request.FILES, instance=obj)
    if any(name not in form.fields or form.fields[name].disabled for name in values):
        raise ToolError("A submitted field is not editable in this admin form.")
    before = gates.before_values(model_admin.model, obj)
    if not form.is_valid():
        raise ToolError("I2G Admin refused the values: " + json.dumps(form_errors(form), ensure_ascii=False))
    if change:
        admin_accounts.refuse_deactivation(model_admin.model, before, form.instance)
    written, formsets = validate_inlines(model_admin, request, form.instance, inlines, change)
    related = {}
    if files or clear or inlines:
        row_changes = written.changes()
        related = {
            "edits_public_rows": bool(row_changes) and affects_public(model_admin.model, before, form.instance),
            "parent": str(obj.pk) if change else None,
            "inlines": inlines or {},
            "inline_changes": _row_hits(row_changes),
            "uploads": {
                k: {"filename": f.name, "size": f.size, "sha256": hashlib.sha256(f.file.getvalue()).hexdigest()}
                for k, f in files.items()
            },
            "clear": list(clear),
        }
    review = confirmation(model_admin, request, form, formsets, created=not change)
    if change:
        review_edits(ctx, form, values)
    gates.require_approval(
        ctx, model_admin.model, before, form, created=not change, related=related, confirmation=review
    )
    if files or clear:
        ctx.note_side_effect("A database rollback cannot restore files in storage.")
    saved = commit_form(model_admin, request, form, formsets, change)
    write_syncs.note_write_syncs(
        ctx, request, [saved, *written.report(request)], was_live=bool(before.get("is_active"))
    )
    return saved, request


def commit_form(model_admin, request, form, formsets, change):
    """Run the same save and history hooks after an adapter or ordinary form has validated."""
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
        raise ToolError("The database refused the change (a duplicate or a missing required value).") from exc
    return saved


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
