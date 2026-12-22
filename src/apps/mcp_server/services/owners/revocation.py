"""An MCP grant never outlives the account trust it was approved under.

A connection acts as its owner. When the owner is deactivated, stops being an Admin, or gets a new password (changed
or reset, which also ends their other sessions), every connection they approved is revoked together with each access
and refresh token it holds, so the AI client needs a fresh approval. A change of active or Admin status in either
direction revokes: access a bulk admin action removed without saving each member (authn's
``members_access_removed``) then never comes back when the account is reactivated or made an Admin again. Django's
own password-hash upgrade on sign-in (the same password, re-hashed) is not a change. Whatever path changed the
account, the bearer and token checks refuse, and revoke, a grant whose owner is no longer an active Admin.

An approval works the same way for the Admin who gave it: when they are deactivated or stop being an Admin, every
approval they gave that no call has used yet ends at once (it shows as lapsed). Whatever path changed the account,
an approval whose Admin is no longer an active one is never used (``core.approvals``).
"""

from django.utils import timezone

from apps.mcp_server.models import McpAccessToken, McpApproval, McpConnection, McpRefreshToken

DEACTIVATED = "Owner deactivated"
REACTIVATED = "Owner reactivated"
DEMOTED = "Owner is no longer an Admin"
PROMOTED = "Owner made an Admin again"
CREDENTIALS_CHANGED = "Owner's password changed or reset"
NOT_ADMIN = "Owner is no longer an active Admin"
BULK_REASONS = {"deactivated": DEACTIVATED, "demoted": DEMOTED}
LOST_ADMIN = frozenset({DEACTIVATED, DEMOTED})
WATCHED = frozenset({"is_active", "is_staff", "password"})
_STORED = "_mcp_stored_account"


def revoke_owner_grants(owner_ids, *, reason: str) -> int:
    """Revoke every connection the owners in ``owner_ids`` approved that is not revoked yet, and every token those
    connections hold. Returns how many connections it revoked."""
    now = timezone.now()
    ids = list(
        McpConnection.objects.filter(owner_id__in=list(owner_ids), revoked_at__isnull=True).values_list("pk", flat=True)
    )
    if not ids:
        return 0
    revoked = McpConnection.objects.filter(pk__in=ids, revoked_at__isnull=True).update(
        revoked_at=now, revoked_by=None, revoke_reason=reason[:200], updated_at=now
    )
    for model in (McpAccessToken, McpRefreshToken):
        model.objects.filter(connection_id__in=ids, revoked_at__isnull=True).update(revoked_at=now)
    return revoked


def end_unused_approvals(approver_ids) -> int:
    """End every approval the Admins in ``approver_ids`` gave that no call has used yet. Returns how many."""
    now = timezone.now()
    unused = McpApproval.objects.filter(
        decided_by_id__in=list(approver_ids), status=McpApproval.Status.APPROVED, expires_at__gt=now
    )
    return unused.update(expires_at=now, updated_at=now)


def _hash_upgrade(member, update_fields) -> bool:
    """Django re-hashing the same password at sign-in (``check_password``'s setter clears ``_password`` and saves the
    ``password`` column alone); ``set_password`` keeps the new raw password in ``_password`` until the save ends."""
    return getattr(member, "_password", None) is None and set(update_fields or ()) == {"password"}


def account_change(stored: dict, member, update_fields=None) -> str | None:
    """Why saving ``member`` over ``stored`` (its saved active, Admin and password state) ends its grants, if it
    does. Only the fields this save writes count."""
    written = WATCHED if update_fields is None else WATCHED & set(update_fields)
    if "is_active" in written and stored["is_active"] != member.is_active:
        return REACTIVATED if member.is_active else DEACTIVATED
    if "is_staff" in written and stored["is_staff"] != member.is_staff:
        return PROMOTED if member.is_staff else DEMOTED
    if "password" in written and stored["password"] != member.password and not _hash_upgrade(member, update_fields):
        return CREDENTIALS_CHANGED
    return None


def remember_account(sender, instance, raw=False, update_fields=None, **kwargs):
    """``pre_save`` on the user model: note the saved state of a member whose save may change it. A raw save (a
    fixture, an MCP rollback, which never writes these fields) is left alone."""
    instance.__dict__.pop(_STORED, None)
    if raw or instance._state.adding or instance.pk is None:
        return
    if update_fields is not None and not WATCHED & set(update_fields):
        return
    stored = sender._default_manager.filter(pk=instance.pk).values(*WATCHED).first()
    if stored is not None:
        instance.__dict__[_STORED] = stored


def revoke_on_account_change(sender, instance, created=False, raw=False, update_fields=None, **kwargs):
    """``post_save`` on the user model: end the member's grants when this save changed what they were approved
    under."""
    stored = instance.__dict__.pop(_STORED, None)
    if stored is None or created or raw:
        return
    reason = account_change(stored, instance, update_fields)
    if reason:
        revoke_owner_grants([instance.pk], reason=reason)
    if reason in LOST_ADMIN:
        end_unused_approvals([instance.pk])


def revoke_on_bulk_removal(sender, member_ids=(), reason="", **kwargs):
    """authn's ``members_access_removed``: a bulk admin action deactivated or demoted members without saving each."""
    revoke_owner_grants(member_ids, reason=BULK_REASONS.get(reason, NOT_ADMIN))
    end_unused_approvals(member_ids)


def connect_receivers() -> None:
    """Called from ``McpServerConfig.ready()``."""
    from django.contrib.auth import get_user_model
    from django.db.models.signals import post_save, pre_save

    from apps.authn.signals import members_access_removed

    member = get_user_model()
    pre_save.connect(remember_account, sender=member, dispatch_uid="mcp_server_remember_account")
    post_save.connect(revoke_on_account_change, sender=member, dispatch_uid="mcp_server_revoke_on_account_change")
    members_access_removed.connect(revoke_on_bulk_removal, dispatch_uid="mcp_server_revoke_on_bulk_removal")
