"""Who may do what with dynamic forms: the feature's single access choke point.

The project has one admin tier (``apps.core.utils.access.user_is_admin``): every Admin may open CMS → Dynamic Forms,
list forms, create forms and read any form's question design. Everything sensitive is per form and comes only from
``DynamicFormGrant`` rows: editing, publishing, responses, review, exports, attachment downloads, deletion and
access management. A form's creator (and whoever duplicates or imports it) receives every capability; operators with
shell access can grant with ``manage.py dynamic_forms_grant``. Django permissions (``has_perm``) and ``is_superuser``
are never consulted: in this project they are true for every Admin.

Residual authority: an Admin can still reach indirect paths outside this feature (impersonating a member, the
background job and Admin Log pages, the database itself). Those are documented, not closed, here.
"""

from django.db import transaction

from apps.core.utils.access import user_is_admin

from .constants import CAPABILITIES, AuditAction

__all__ = [
    "CAPABILITIES",
    "can_use_forms_admin",
    "form_capabilities",
    "forms_with_capability",
    "grant_all",
    "has_capability",
    "revoke_grant",
    "set_grant",
]


def can_use_forms_admin(user) -> bool:
    """List forms, create forms and view question design (read-only)."""
    return user_is_admin(user)


def _clean_capabilities(capabilities) -> list[str]:
    values = set(capabilities or ())
    unknown = values - set(CAPABILITIES)
    if unknown:
        raise ValueError(f"Unknown form capabilities: {', '.join(sorted(map(str, unknown)))}")
    return [capability for capability in CAPABILITIES if capability in values]


def form_capabilities(user, form) -> frozenset:
    """The capabilities ``user`` holds on ``form``: empty unless the user is an Admin with a grant on it."""
    from .models import DynamicFormGrant

    if not user_is_admin(user) or form is None or getattr(form, "pk", None) is None:
        return frozenset()
    stored = DynamicFormGrant.objects.filter(form_id=form.pk, member_id=user.pk).values_list("capabilities", flat=True)
    granted = stored.first() or []
    return frozenset(capability for capability in granted if capability in CAPABILITIES)


def has_capability(user, form, capability: str) -> bool:
    if capability not in CAPABILITIES:
        raise ValueError(f"Unknown form capability: {capability!r}")
    return capability in form_capabilities(user, form)


def forms_with_capability(user, capability: str):
    """QuerySet of the forms on which ``user`` holds ``capability`` (none for non-Admins)."""
    from .models import DynamicForm, DynamicFormGrant

    if capability not in CAPABILITIES:
        raise ValueError(f"Unknown form capability: {capability!r}")
    if not user_is_admin(user):
        return DynamicForm.objects.none()
    # Grants per member are few; filtering the JSON list in Python keeps SQLite and PostgreSQL identical.
    grants = DynamicFormGrant.objects.filter(member_id=user.pk).values_list("form_id", "capabilities")
    form_ids = [form_id for form_id, granted in grants if capability in (granted or [])]
    return DynamicForm.objects.filter(pk__in=form_ids)


def grant_all(form, member, *, granted_by=None):
    """Give ``member`` every capability on ``form`` (creator, duplicator, importer). Not audited separately: the
    creating action is."""
    from .models import DynamicFormGrant

    grant, _ = DynamicFormGrant.objects.update_or_create(
        form=form, member=member, defaults={"capabilities": list(CAPABILITIES), "granted_by": granted_by}
    )
    return grant


def set_grant(form, member, capabilities, *, granted_by=None):
    """Create or replace ``member``'s capabilities on ``form`` and audit it. Only Admins can hold capabilities."""
    from .models import DynamicFormGrant
    from .services.lifecycle.audit import record

    if not user_is_admin(member):
        raise ValueError("Only active Admins can hold form capabilities.")
    values = _clean_capabilities(capabilities)
    if not values:
        raise ValueError("Choose at least one capability, or remove the grant.")
    with transaction.atomic():
        grant, created = DynamicFormGrant.objects.select_for_update().get_or_create(
            form=form, member=member, defaults={"capabilities": values, "granted_by": granted_by}
        )
        if not created and grant.capabilities == values:
            return grant
        previous = [] if created else list(grant.capabilities or [])
        if not created:
            grant.capabilities = values
            grant.granted_by = granted_by
            grant.save(update_fields=["capabilities", "granted_by", "updated_at"])
        action = AuditAction.GRANT_ADDED if created else AuditAction.GRANT_CHANGED
        details = {"member_ref": str(member.pk), "capabilities": values, "previous": previous}
        record(action, actor=granted_by, form=form, target_ref=grant.pk, details=details)
    return grant


def revoke_grant(form, member, *, actor=None, capabilities=None) -> bool:
    """Remove ``capabilities`` (all when ``None``) from ``member``'s grant on ``form``. Returns whether anything
    changed. A grant left with no capability is deleted."""
    from .models import DynamicFormGrant
    from .services.lifecycle.audit import record

    remove = set(_clean_capabilities(CAPABILITIES if capabilities is None else capabilities))
    with transaction.atomic():
        grant = DynamicFormGrant.objects.select_for_update().filter(form=form, member=member).first()
        if grant is None:
            return False
        previous = list(grant.capabilities or [])
        remaining = [capability for capability in previous if capability not in remove]
        if remaining == previous:
            return False
        details = {"member_ref": str(member.pk), "capabilities": remaining, "previous": previous}
        if remaining:
            grant.capabilities = remaining
            grant.save(update_fields=["capabilities", "updated_at"])
            record(AuditAction.GRANT_CHANGED, actor=actor, form=form, target_ref=grant.pk, details=details)
        else:
            record(AuditAction.GRANT_REMOVED, actor=actor, form=form, target_ref=grant.pk, details=details)
            grant.delete()
    return True
