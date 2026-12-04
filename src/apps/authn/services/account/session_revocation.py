"""End a member's signed-in sessions: blacklist their outstanding JWT refresh tokens."""

from __future__ import annotations

from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken


def _kept_jti(member, keep_refresh: str | None) -> str | None:
    """The jti of ``keep_refresh`` when it is a valid refresh token that belongs to ``member``."""
    if not keep_refresh or not isinstance(keep_refresh, str):
        return None
    try:
        token = RefreshToken(keep_refresh)
    except TokenError:
        return None
    if str(token.get("member_uuid")) != str(member.pk):
        return None
    return str(token["jti"])


def revoke_member_sessions(member, *, keep_refresh: str | None = None) -> int:
    """Blacklist every outstanding refresh token of ``member``, except ``keep_refresh`` (the caller's own session).

    A password set, reset or changed must end the sessions a stolen token could still renew. Access tokens already
    issued stay valid until they expire (an hour). Returns the number of tokens newly blacklisted.
    """
    keep = _kept_jti(member, keep_refresh)
    outstanding = OutstandingToken.objects.filter(user=member, blacklistedtoken__isnull=True)
    if keep:
        outstanding = outstanding.exclude(jti=keep)
    revoked = BlacklistedToken.objects.bulk_create(
        [BlacklistedToken(token=token) for token in outstanding], ignore_conflicts=True
    )
    return len(revoked)
