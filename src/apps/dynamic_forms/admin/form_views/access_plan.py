"""Plan one Access page update. Both interfaces hold the form lock while validating and applying it."""

from django.contrib.auth import get_user_model
from django.db import transaction

from ...access import can_use_forms_admin, revoke_grant, set_grant
from ...constants import CAPABILITIES
from ...models import DynamicFormGrant

LAST_MANAGER = (
    "At least one active Admin must keep “Manage access and delete the form”. Give it to someone else before "
    "removing it from the last holder."
)
NEW_WITHOUT_CAPABILITIES = "Choose at least one capability for the person you are adding."
UNKNOWN_MEMBER = "Choose an active Admin to add."


def current_grants(form) -> list:
    return list(DynamicFormGrant.objects.filter(form=form).select_related("member", "granted_by"))


def candidates(form):
    held = DynamicFormGrant.objects.filter(form=form).values("member_id")
    return (
        get_user_model()
        .objects.filter(is_staff=True, is_active=True)
        .exclude(pk__in=held)
        .order_by("first_name", "email")
    )


def _selected(values):
    return [capability for capability in CAPABILITIES if capability in values]


def plan_grants(grants, candidates, replacements, *, new_id="", capabilities=()):
    """Change only submitted existing rows and optionally add one active Admin."""
    changes = {
        grant: _selected(replacements[str(grant.member_id)]) for grant in grants if str(grant.member_id) in replacements
    }
    new_member = next((member for member in candidates if str(member.pk) == new_id), None) if new_id else None
    new_caps = _selected(capabilities) if new_member else []
    errors = []
    if new_id and new_member is None:
        errors.append(UNKNOWN_MEMBER)
    if new_member is not None and not new_caps:
        errors.append(NEW_WITHOUT_CAPABILITIES)
    after = [(grant.member, changes.get(grant, list(grant.capabilities or []))) for grant in grants]
    after.append((new_member, new_caps))
    if not any("manage_access" in caps and can_use_forms_admin(member) for member, caps in after):
        errors.append(LAST_MANAGER)
    return changes, new_member, new_caps, errors


@transaction.atomic
def apply_grants(actor, form, changes, new_member, new_caps) -> int:
    changed = 0
    for grant, capabilities in changes.items():
        if capabilities == _selected(grant.capabilities or []):
            continue
        if capabilities:
            set_grant(form, grant.member, capabilities, granted_by=actor)
        else:
            revoke_grant(form, grant.member, actor=actor)
        changed += 1
    if new_member is not None:
        set_grant(form, new_member, new_caps, granted_by=actor)
        changed += 1
    return changed
