"""How an approval preview names the member accounts a call changes, and what only the approving Admin is told.

A member's preview names each account by name and email: an account with neither would show only its UUID, and the
approving Admin could not tell whose it is. When the call deactivates an Admin, the preview also carries a note under
``APPROVER_NOTE``: the AI client is never told which members are Admins (no MCP tool reads ``is_staff``), but the
Admin deciding in I2G Admin must know what approving costs. D-15 (``members.admin_accounts``) refuses those calls
before any preview, so the note is a second line of defence.
"""

from django.conf import settings

from ...core.approvals import APPROVER_NOTE

# What deactivating an Admin does (``Member.save`` and the bulk action demote, ``owners.revocation`` ends the rest).
ONE_ADMIN = (
    "This account is an Admin: deactivating it also removes its Admin access (reactivating does not restore it), "
    "ends its MCP connections and ends the approvals it gave that no call has used yet."
)
SOME_ADMINS = (
    "{names} {verb}: deactivating an Admin also removes their Admin access (reactivating does not restore it), ends "
    "their MCP connections and ends the approvals they gave that no call has used yet."
)
DEACTIVATING_ACTIONS = frozenset({"deactivate_members"})


def is_member_model(model) -> bool:
    return model._meta.label_lower == settings.AUTH_USER_MODEL.lower()


def member_details(member) -> dict:
    """The name and email the approving Admin knows the account by: its primary contact email, else the email on
    the account itself."""
    return {"name": member.get_full_name() or None, "email": member.get_primary_email() or member.email or None}


def record_details(model, obj) -> dict:
    """What an action preview adds to one selected record: a member's name and email."""
    return member_details(obj) if is_member_model(model) else {}


def _active_admins(model, pks) -> set[str]:
    """The pks among ``pks`` whose stored account is an active Admin (before the call changes anything)."""
    admins = model._default_manager.filter(pk__in=list(pks), is_active=True, is_staff=True)
    return {str(pk) for pk in admins.values_list("pk", flat=True)}


def update_review(model, instance, hits: list[dict]) -> dict:
    """What ``update_record``'s approval preview adds for a member: whose account it is, and the approver's note when
    the call deactivates an Admin."""
    if not is_member_model(model):
        return {}
    review = {"member": member_details(instance)}
    deactivates = any(hit.get("field") == "is_active" and hit.get("to") is False for hit in hits)
    if deactivates and _active_admins(model, [instance.pk]):
        review[APPROVER_NOTE] = ONE_ADMIN
    return review


def action_review(model, action: str, selected) -> dict:
    """The approver's note for an admin action that deactivates members, when the selection holds Admins."""
    if action not in DEACTIVATING_ACTIONS or not is_member_model(model):
        return {}
    admins = _active_admins(model, [obj.pk for obj in selected])
    names = [_label(obj) for obj in selected if str(obj.pk) in admins]
    if not names:
        return {}
    verb = "is an Admin" if len(names) == 1 else "are Admins"
    return {APPROVER_NOTE: SOME_ADMINS.format(names=", ".join(names), verb=verb)}


def _label(member) -> str:
    details = member_details(member)
    return details["name"] or details["email"] or str(member.pk)
