"""Hooks the request limiter needs: count the ``mcp`` route scope per bearer token, not per (campus-shared) IP."""

import hashlib


def bearer_key(request) -> str | None:
    """The key the ``mcp`` scope counts a request under: a hash of its bearer token (None: no token, so the
    limiter falls back to the signed-in person, then to the aggregate cap alone)."""
    parts = request.META.get("HTTP_AUTHORIZATION", "").split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return hashlib.sha256(parts[1].encode("utf-8")).hexdigest()


def register_limits() -> None:
    from apps.core.services.request_limits import register_identity_resolver

    register_identity_resolver("mcp", bearer_key)
