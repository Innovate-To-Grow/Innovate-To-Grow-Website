"""End a member's signed-in sessions: blacklist their outstanding JWT refresh tokens and revoke step-up grants.

Also the upkeep of those token tables: ``flush_expired_tokens`` deletes the tokens that have expired.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from django.utils import timezone
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

# Outstanding tokens deleted per batch by ``flush_expired_tokens``: the batch size of the worker's other cleanups.
FLUSH_BATCH_SIZE = 1000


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


def revoke_step_up_grants(member) -> int:
    """Revoke every live account step-up grant of ``member``; returns how many were revoked."""
    from apps.authn.models import AccountStepUpGrant

    now = timezone.now()
    return AccountStepUpGrant.objects.filter(member=member, revoked_at__isnull=True, expires_at__gt=now).update(
        revoked_at=now, updated_at=now
    )


def revoke_member_sessions(member, *, keep_refresh: str | None = None) -> int:
    """Blacklist every outstanding refresh token of ``member``, except ``keep_refresh`` (the caller's own session).

    A password set, reset or changed must end the sessions a stolen token could still renew. Access tokens already
    issued stay valid until they expire (an hour). Every live step-up grant is revoked too, the caller's included (a
    new one costs one more code). Returns the number of tokens newly blacklisted.
    """
    revoke_step_up_grants(member)
    keep = _kept_jti(member, keep_refresh)
    outstanding = OutstandingToken.objects.filter(user=member, blacklistedtoken__isnull=True)
    if keep:
        outstanding = outstanding.exclude(jti=keep)
    revoked = BlacklistedToken.objects.bulk_create(
        [BlacklistedToken(token=token) for token in outstanding], ignore_conflicts=True
    )
    return len(revoked)


def flush_expired_tokens(
    *,
    now: datetime | None = None,
    batch_size: int = FLUSH_BATCH_SIZE,
    should_stop: Callable[[], bool] | None = None,
) -> int:
    """Delete the outstanding tokens that have expired, with their blacklist entries; returns how many tokens went.

    The rows SimpleJWT's ``manage.py flushexpiredtokens`` deletes (``expires_at <= now``), ``batch_size`` at a time.
    That command loads every expired row into memory and deletes them in one transaction, which on a table that has
    never been flushed is a run of unknown size inside the worker that also sends the login codes. Each batch here
    commits on its own, and ``should_stop`` (the worker's shutdown flag) is asked before every batch: a stop request
    ends the flush after the batch in flight, and the next run carries on.

    Only expired tokens are touched, so a token that is blacklisted but has not expired keeps both rows: its blacklist
    entry is what refuses it until its own ``exp`` claim does. Once that claim has passed, the token is refused whether
    or not it is listed, and the rows are dead weight.
    """
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1.")
    expired = OutstandingToken.objects.filter(expires_at__lte=now or timezone.now())
    flushed = 0
    while not (should_stop is not None and should_stop()):
        # ``order_by()`` drops the model's default ordering (by user), which would sort the whole table.
        batch = list(expired.order_by().values_list("pk", flat=True)[:batch_size])
        if not batch:
            break
        # ``BlacklistedToken.token`` cascades, so a token's blacklist entry goes with it in the same batch.
        _total, deleted = OutstandingToken.objects.filter(pk__in=batch).delete()
        removed = deleted.get(OutstandingToken._meta.label, 0)
        flushed += removed
        if not removed or len(batch) < batch_size:
            break
    return flushed
