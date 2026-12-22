"""D-15: no MCP call deactivates or deletes the account of an active Admin.

Deactivating an Admin also removes their Admin access, and reactivating does not bring it back (``Member.save`` and the
bulk action demote), so it changes ``is_staff`` by another route, and no MCP tool ever changes ``is_staff``. Deleting
an Admin removes that access with the account, and a rollback could only recreate the account closed. Both stay in
I2G Admin, under its own lockout rules (never your own account, never the last active Admin). The refusals come before
any approval is requested: no Admin is asked to approve what MCP will not do.
"""

from django.conf import settings

from ..core import PermissionDeniedError

DEACTIVATE = (
    "Deactivate Admins in I2G Admin: deactivating an Admin also removes their Admin access for good, which no MCP "
    "call may change."
)
DELETE = "Delete Admins in I2G Admin: deleting an Admin removes their Admin access, which no MCP call may change."
# Admin actions that deactivate the members they select.
DEACTIVATING_ACTIONS = frozenset({"deactivate_members"})


def is_member_model(model) -> bool:
    return model._meta.label_lower == settings.AUTH_USER_MODEL.lower()


def _label(member) -> str:
    return member.get_full_name() or member.get_primary_email() or member.email or str(member.pk)


def refuse_admins(model, pks, *, deleting: bool = False) -> None:
    """``PermissionDeniedError`` when ``pks`` name the stored account of an active Admin (``model``: the member
    model; any other model passes)."""
    if not is_member_model(model):
        return
    admins = list(model._default_manager.filter(pk__in=list(pks), is_active=True, is_staff=True).order_by("pk"))
    if not admins:
        return
    names = ", ".join(_label(member) for member in admins)
    verb = "is an Admin" if len(admins) == 1 else "are Admins"
    raise PermissionDeniedError(f"Nothing was changed: {names} {verb}. {DELETE if deleting else DEACTIVATE}")


def refuse_deactivation(model, before: dict, instance) -> None:
    """``update_record``: refuse switching off the account of an active Admin (``before``: the gated stored values)."""
    if is_member_model(model) and before.get("is_active") and not instance.is_active:
        refuse_admins(model, [instance.pk])


def refuse_action(model, action: str, pks) -> None:
    """``run_admin_action``: refuse an action that deactivates members when the selection holds an active Admin."""
    if action in DEACTIVATING_ACTIONS:
        refuse_admins(model, pks)
