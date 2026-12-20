"""Hourly purge of the MCP server's rows (the background worker and ``mcp_server_cleanup``).

Authorization requests, codes and tokens are useless once expired, and their hashes need not sit in the database for
ever. The audit trail is kept for a retention period, then deleted: the call log (arguments and write results may
hold personal data), the changes it recorded (full before/after rows, so a call can no longer be rolled back once
they go) and the approval requests. ``MCP_AUDIT_RETENTION_DAYS`` in the settings changes the period (default
``AUDIT_RETENTION_DAYS``). Connections are kept: they name only the Admin and the client.

Refresh tokens are the one subtlety: a used one is kept until it expires, because presenting it again is how the token
endpoint detects a stolen copy and revokes the connection. Once the connection itself is revoked or expired, every
token on it is dead weight and goes.
"""

from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from apps.mcp_server.models import (
    McpAccessToken,
    McpApproval,
    McpAuthorizationCode,
    McpAuthorizationRequest,
    McpCallLog,
    McpChange,
    McpRefreshToken,
)

BATCH_SIZE = 1_000
AUDIT_RETENTION_DAYS = 90
NOTHING_PURGED = {
    "requests": 0,
    "codes": 0,
    "access_tokens": 0,
    "refresh_tokens": 0,
    "calls": 0,
    "changes": 0,
    "approvals": 0,
}


def retention_days() -> int:
    """How many days the call log, its changes and the approvals are kept (at least one)."""
    return max(1, int(getattr(settings, "MCP_AUDIT_RETENTION_DAYS", AUDIT_RETENTION_DAYS)))


def _connection_ended(now) -> Q:
    return Q(connection__revoked_at__isnull=False) | Q(connection__expires_at__lte=now)


def _expired_querysets(now) -> dict:
    kept_since = now - timedelta(days=retention_days())
    return {
        "requests": McpAuthorizationRequest.objects.filter(expires_at__lte=now),
        "codes": McpAuthorizationCode.objects.filter(expires_at__lte=now),
        "access_tokens": McpAccessToken.objects.filter(
            Q(expires_at__lte=now) | Q(revoked_at__isnull=False) | _connection_ended(now)
        ),
        "refresh_tokens": McpRefreshToken.objects.filter(Q(expires_at__lte=now) | _connection_ended(now)),
        # Deleting a call deletes its changes with it (counted under "changes").
        "calls": McpCallLog.objects.filter(created_at__lt=kept_since),
        "approvals": McpApproval.objects.filter(created_at__lt=kept_since),
    }


def _delete_in_batches(queryset, should_stop) -> tuple[dict, bool]:
    """Delete ``queryset`` a batch at a time; ``(deleted per model label, stopped)``. A stop request ends it after
    the batch."""
    deleted = {}
    while True:
        pks = list(queryset.values_list("pk", flat=True)[:BATCH_SIZE])
        if not pks:
            return deleted, False
        _total, by_model = queryset.model.objects.filter(pk__in=pks).delete()
        for label, count in by_model.items():
            deleted[label] = deleted.get(label, 0) + count
        if should_stop is not None and should_stop():
            return deleted, True


def purge_expired_mcp_records(should_stop=None) -> dict:
    """Delete expired MCP authorization requests, codes and tokens, and the audit rows past retention; counts by kind."""
    result = dict(NOTHING_PURGED)
    for kind, queryset in _expired_querysets(timezone.now()).items():
        deleted, stopped = _delete_in_batches(queryset, should_stop)
        result[kind] = deleted.get(queryset.model._meta.label, 0)
        if kind == "calls":
            result["changes"] = deleted.get(McpChange._meta.label, 0)
        if stopped:
            break
    return result
