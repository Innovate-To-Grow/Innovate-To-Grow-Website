"""Origin checks for /mcp (the spec requires refusing a present but unexpected Origin: DNS-rebinding defence).

No CORS headers are served, so a browser page cannot actually call /mcp, from these origins or any other: the
JSON POST needs a preflight that never succeeds. Claude.ai and ChatGPT connect server-side; their origins stay on
the list only so that a vendor proxy which forwards its product's Origin header is not refused.
"""

from django.conf import settings

from .urls import issuer

KNOWN_CLIENT_ORIGINS = ("https://claude.ai", "https://chatgpt.com")


def origin_allowed(origin: str | None) -> bool:
    """Server-side clients send no Origin; a browser-based one must come from the site or a known AI client."""
    if not origin:
        return True
    allowed = {issuer(), *KNOWN_CLIENT_ORIGINS, *getattr(settings, "MCP_EXTRA_ALLOWED_ORIGINS", ())}
    return origin.rstrip("/") in allowed
