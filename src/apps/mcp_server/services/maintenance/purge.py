"""Hourly purge of the MCP server's short-lived rows (the background worker and ``mcp_server_cleanup``).

Authorization requests, codes, tokens and confirmation codes are useless once expired, and their hashes need not sit in
the database for ever. Connections, the call log and changes are kept: they are the audit trail (who connected which
client, and what it did), and a rollback needs the changes.

Refresh tokens are the one subtlety: a used one is kept until it expires, because presenting it again is how the token
endpoint detects a stolen copy and revokes the connection. Once the connection itself is revoked or expired, every
token on it is dead weight and goes.
"""

from django.db.models import Q
from django.utils import timezone

from apps.mcp_server.models import (
    McpAccessToken,
    McpAuthorizationCode,
    McpAuthorizationRequest,
    McpConfirmation,
    McpRefreshToken,
)

BATCH_SIZE = 1_000
NOTHING_PURGED = {"requests": 0, "codes": 0, "access_tokens": 0, "refresh_tokens": 0, "confirmations": 0}


def _connection_ended(now) -> Q:
    return Q(connection__revoked_at__isnull=False) | Q(connection__expires_at__lte=now)


def _expired_querysets(now) -> dict:
    return {
        "requests": McpAuthorizationRequest.objects.filter(expires_at__lte=now),
        "codes": McpAuthorizationCode.objects.filter(expires_at__lte=now),
        "access_tokens": McpAccessToken.objects.filter(
            Q(expires_at__lte=now) | Q(revoked_at__isnull=False) | _connection_ended(now)
        ),
        "refresh_tokens": McpRefreshToken.objects.filter(Q(expires_at__lte=now) | _connection_ended(now)),
        "confirmations": McpConfirmation.objects.filter(expires_at__lte=now),
    }


def _delete_in_batches(queryset, should_stop) -> tuple[int, bool]:
    """Delete ``queryset`` a batch at a time; ``(deleted, stopped)``. A stop request ends it after the batch."""
    deleted = 0
    while True:
        pks = list(queryset.values_list("pk", flat=True)[:BATCH_SIZE])
        if not pks:
            return deleted, False
        _total, by_model = queryset.model.objects.filter(pk__in=pks).delete()
        deleted += by_model.get(queryset.model._meta.label, 0)
        if should_stop is not None and should_stop():
            return deleted, True


def purge_expired_mcp_records(should_stop=None) -> dict:
    """Delete expired MCP authorization requests, codes, tokens and confirmations; counts by kind."""
    result = dict(NOTHING_PURGED)
    for kind, queryset in _expired_querysets(timezone.now()).items():
        result[kind], stopped = _delete_in_batches(queryset, should_stop)
        if stopped:
            break
    return result
