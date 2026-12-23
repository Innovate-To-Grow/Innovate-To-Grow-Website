"""Keep the Admin's typed confirmation for ordinary saves alongside the stronger full-access gates."""

from ...core import WRITE

REVIEW = "I2G Admin requires confirmation before saving this form."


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
