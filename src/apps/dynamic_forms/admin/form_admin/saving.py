"""Save the builder page: the form's own fields (audited by name), then the draft through ``save_draft``.

Runs inside the admin change view's transaction, after ``DynamicFormChangeForm`` validated the draft under the form
row's lock; ``save_draft`` checks the expected revision again under the same lock.
"""

from ...constants import AuditAction
from ...services.lifecycle import record, register_new_form, save_draft


def save_new_form(request, obj) -> None:
    """The admin's add view: save, make the creator the owner with every capability, audit ``form_created``."""
    obj.save()
    register_new_form(obj, request.user)


def save_builder_form(request, obj, form) -> None:
    """``form.clean()`` checked the posted revision under the row lock. Every save that writes something bumps it once
    (``save_draft`` does when the draft changed, else the form's own save), so a page opened earlier is refused."""
    changed = form.form_changes()
    update = getattr(form, "draft_update", None)
    if changed:
        obj.updated_by = request.user
        bump = ["draft_revision"] if update is None else []
        obj.draft_revision = form.current_revision + (1 if bump else 0)
        obj.save(update_fields=[*changed, *bump, "updated_by", "updated_at"])
        record(AuditAction.FORM_UPDATED, actor=request.user, form=obj, details={"changed": sorted(changed)})
    if update is not None:
        save_draft(
            obj,
            items=update["items"],
            settings=update["settings"],
            expected_revision=form.current_revision,
            actor=request.user,
            access_mode=obj.access_mode,
        )
