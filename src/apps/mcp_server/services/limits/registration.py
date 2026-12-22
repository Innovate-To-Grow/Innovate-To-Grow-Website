"""Hooks the request limiter needs.

The ``mcp`` route scope counts a request per live MCP access token, not per (campus-shared) IP. Only requests that
carry such a token (or come from a signed-in person, such as an Admin on the consent page) stay in ``mcp``: every
other MCP request (discovery, the OAuth endpoints, a missing, expired, revoked or made-up token) is counted in
``mcp-public``, per IP and under that scope's own aggregate cap. So anonymous traffic can never use up the aggregate
cap the live connections count in, and a made-up bearer token never gets a bucket of its own.
"""

from django.utils import timezone

from apps.mcp_server.models import McpAccessToken
from apps.mcp_server.models.secrets import hash_secret

SCOPE = "mcp"
PUBLIC_SCOPE = "mcp-public"
_MEMO = "_mcp_live_bearer"


def _bearer(request) -> str | None:
    parts = request.META.get("HTTP_AUTHORIZATION", "").split()
    return parts[1] if len(parts) == 2 and parts[0].lower() == "bearer" else None


def live_bearer(request) -> str | None:
    """The hash of the request's bearer token when it is a live MCP access token (unrevoked and unexpired, on an
    unrevoked and unexpired connection), else None. Looked up at most once per request."""
    if hasattr(request, _MEMO):
        return getattr(request, _MEMO)
    raw = _bearer(request)
    digest = hash_secret(raw) if raw else None
    if digest is not None:
        now = timezone.now()
        live = McpAccessToken.objects.filter(
            token_hash=digest,
            revoked_at__isnull=True,
            expires_at__gt=now,
            connection__revoked_at__isnull=True,
            connection__expires_at__gt=now,
        ).exists()
        digest = digest if live else None
    setattr(request, _MEMO, digest)
    return digest


def bearer_key(request) -> str | None:
    """The key the ``mcp`` scope counts a request under: the hash of its live token (None: the limiter falls back to
    the signed-in person)."""
    return live_bearer(request)


def has_live_token(request) -> bool:
    """Whether the request may be counted in ``mcp`` rather than ``mcp-public`` (the limiter's priority check)."""
    return live_bearer(request) is not None


def register_limits() -> None:
    from apps.core.services.request_limits import register_identity_resolver, register_priority_check

    register_identity_resolver(SCOPE, bearer_key)
    register_priority_check(SCOPE, has_live_token, unproven=PUBLIC_SCOPE)
