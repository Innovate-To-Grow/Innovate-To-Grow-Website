"""Ordinary form reviews and the display-only values a signed-in reviewer can compare."""

from django import forms

from apps.core.admin.confirmation.post_data import is_sensitive_field
from apps.mcp_server.services.audit.display import is_secret

from ...core import WRITE
from ...core.results import redact

REVIEW = "I2G Admin requires confirmation before saving this form."


def review_edits(ctx, form, submitted):
    """Snapshot only simple, submitted edits. Never fetch a later version to populate the 'before' column."""
    changes = {}
    for name in form.changed_data:
        if name not in submitted or name not in form.initial or name not in form.cleaned_data:
            continue
        if is_secret(name) or is_sensitive_field(name, form) or isinstance(form.fields[name], forms.JSONField):
            continue
        old, new = form.initial[name], form.cleaned_data[name]
        if not all(isinstance(value, str | int | float | type(None)) for value in (old, new)):
            continue
        if old != new:
            changes[name] = {"label": str(form.fields[name].label or name), "from": old, "to": new}
    if changes:
        ctx.admin_review["edits"] = redact(changes)


def confirmation(ma, request, form, formsets, *, created):
    """Use the real form diff and warnings. Never copy raw form, credential or previous field values to the client."""
    if not hasattr(ma, "save_confirmation") or ma._should_skip_confirmation(request):
        return None
    diff = ma.save_confirmation(
        request, None if created else form.instance, form, formsets, "add" if created else "change"
    )
    if diff is None:
        return None
    warnings = [row["new_value"] for row in diff if row.get("field") in {"sign-in-warning", "personal_links_revoked"}]
    return {"changed_fields": [str(row["label"]) for row in diff], "warnings": warnings}


def confirm_page(ctx, ma, request, form, *, created):
    review = confirmation(ma, request, form, [], created=created)
    if review is not None:
        ctx.require_approval(
            [REVIEW], {"model": ma.model._meta.label, "route": form.instance.route, **review}, access=WRITE
        )
