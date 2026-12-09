"""Recording which password-transport scheme each sign-in / password request used, so a date to stop accepting RSA
can be set from real traffic (docs/architecture/post-quantum-migration.md, "Monitoring the RSA fallback").

One INFO line per request on the ``apps.authn.password_transport`` logger: the scheme, the path and a coarse browser
family + major version. Never the password, the ciphertext, the key id, the IP address or the full User-Agent.
CloudWatch Logs Insights:
    filter @message like /password_transport/ | parse @message "scheme=* path=* client=*" as scheme, path, client
    | stats count(*) by scheme, client
"""

import logging
import re

logger = logging.getLogger("apps.authn.password_transport")

SCHEME_HYBRID = "hybrid"
SCHEME_RSA = "rsa"
SCHEME_PLAINTEXT = "plaintext"

# Order matters: Edge and Opera also say "Chrome", Chrome also says "Safari".
_BROWSER_PATTERNS = (
    ("edge", re.compile(r"Edg(?:e|A|iOS)?/(\d+)")),
    ("opera", re.compile(r"OPR/(\d+)")),
    ("samsung", re.compile(r"SamsungBrowser/(\d+)")),
    ("firefox", re.compile(r"(?:Firefox|FxiOS)/(\d+)")),
    ("chrome", re.compile(r"(?:Chrome|CriOS)/(\d+)")),
    ("safari", re.compile(r"Version/(\d+)[.\d]* (?:Mobile/\S+ )?Safari/")),
)


def client_family(user_agent: str) -> str:
    """``<family>/<major>`` (e.g. ``chrome/131``) or ``other`` — coarse enough to carry no identity."""
    for family, pattern in _BROWSER_PATTERNS:
        match = pattern.search(user_agent or "")
        if match:
            return f"{family}/{match.group(1)}"
    return "other"


def record_scheme(scheme: str, request=None) -> None:
    """Log the scheme one request used (``request`` optional: without it, path and client are ``-``)."""
    path = getattr(request, "path", None) or "-"
    user_agent = request.META.get("HTTP_USER_AGENT", "") if request is not None else ""
    client = client_family(user_agent) if request is not None else "-"
    logger.info("password_transport scheme=%s path=%s client=%s", scheme, path, client)
