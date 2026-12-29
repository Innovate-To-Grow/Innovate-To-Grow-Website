"""Apply the MemberAdmin lockout rules when MCP prepares a destructive selection."""

from django.conf import settings

from apps.authn.services.members.admins import DEACTIVATE, DELETE, admin_removal_refusal

from ..core import PermissionDeniedError
from ..core.approvals import APPROVER_NOTE

REMOVAL = "removes_admin_access"
REMOVAL_EFFECT = "Rolling back the member record does not restore Admin access, connections or approvals."
REMOVAL_ACTIONS = {"deactivate_members": DEACTIVATE, "delete_selected": DELETE}


def is_member_model(model):
    return model._meta.label_lower == settings.AUTH_USER_MODEL.lower()


def check_removal(model, request, selected, *, action):
    if not is_member_model(model):
        return False
    admins = [member for member in selected if member.is_active and member.is_staff]
    refusal = admin_removal_refusal(request.user, admins, action=action)
    if refusal:
        raise PermissionDeniedError(refusal)
    return bool(admins)


def deletion_review():
    return {
        REMOVAL: True,
        APPROVER_NOTE: "This selection includes an active Admin. Deletion removes the account and its Admin access.",
    }
