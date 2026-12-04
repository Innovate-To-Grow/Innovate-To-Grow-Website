"""Allowlist service for CMS ``embed`` block iframe sources.

Hosts come from the admin-managed `CMSEmbedAllowedHost` table. Entries may be
exact (`docs.google.com`) or subdomain wildcards (`*.youtube.com`). Lookups are
cached for a short TTL to keep block validation cheap.
"""

import hashlib
import json
import re
from urllib.parse import urlparse

from django.core.cache import cache

CACHE_KEY = "cms:embed-allowed-hosts:v1"
CACHE_TTL = 60

# Browsers parse URLs with the WHATWG algorithm, which reads "\" as "/" and drops
# tabs/newlines, while urllib keeps them as ordinary characters. A src that the two
# parsers could read differently is rejected instead of being interpreted.
_AMBIGUOUS_URL_CHARS_RE = re.compile(r"[\\\x00-\x1f\x7f]")
# A plain DNS name (IDNs in their xn-- form): no percent-escapes, Unicode, spaces or brackets.
_PLAIN_HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*$")


class InvalidEmbedURL(ValueError):
    """Raised when an embed src is missing, not https, or otherwise malformed."""


def parse_embed_url(src: str) -> tuple[str, str]:
    """Return `(scheme, host)` for a well-formed https embed URL.

    Raises `InvalidEmbedURL` if the URL is empty, relative, non-https, has no
    host, or is ambiguous (backslashes, control characters, credentials before
    the host, a host that is not a plain DNS name, an invalid port). The
    returned host is lowercase with any port stripped.
    """
    if not src or not isinstance(src, str):
        raise InvalidEmbedURL("Embed 'src' is required.")

    candidate = src.strip()
    if _AMBIGUOUS_URL_CHARS_RE.search(candidate):
        raise InvalidEmbedURL("Embed 'src' must not contain backslashes or control characters.")

    try:
        parsed = urlparse(candidate)
        _ = parsed.port  # raises ValueError for a non-numeric or out-of-range port
    except ValueError as exc:
        raise InvalidEmbedURL("Embed 'src' is not a valid URL.") from exc

    scheme = (parsed.scheme or "").lower()
    if scheme != "https":
        raise InvalidEmbedURL("Embed 'src' must use https.")

    if "@" in parsed.netloc:
        raise InvalidEmbedURL("Embed 'src' must not contain a user name or password before the host.")

    host = (parsed.hostname or "").lower()
    if not host:
        raise InvalidEmbedURL("Embed 'src' must include a host.")
    if not _PLAIN_HOST_RE.match(host):
        raise InvalidEmbedURL("Embed 'src' host must be a plain domain name (letters, digits, hyphens and dots).")

    return scheme, host


def get_allowed_hosts() -> list[str]:
    """Return the list of active allowed hostnames (cached)."""
    cached = cache.get(CACHE_KEY)
    if cached is not None:
        return cached

    from apps.cms.models import CMSEmbedAllowedHost

    hosts = list(CMSEmbedAllowedHost.objects.filter(is_active=True).values_list("hostname", flat=True))
    cache.set(CACHE_KEY, hosts, CACHE_TTL)
    return hosts


def get_allowed_hosts_snapshot() -> dict[str, object]:
    """Return the public allowlist and a deterministic content revision."""

    hosts = sorted({host.strip().lower() for host in get_allowed_hosts() if host.strip()})
    encoded = json.dumps(hosts, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return {"hosts": hosts, "revision": hashlib.sha256(encoded).hexdigest()}


def invalidate_cache() -> None:
    cache.delete(CACHE_KEY)


def is_host_allowed(host: str) -> bool:
    """Return True if `host` matches any active entry (exact or wildcard)."""
    host = (host or "").lower()
    if not host:
        return False
    for entry in get_allowed_hosts():
        entry = entry.lower()
        if entry.startswith("*."):
            # Wildcard entries match subdomains only. To allow the apex
            # (e.g. example.com) add a separate non-wildcard row — silently
            # matching the apex here would broaden trust past what the admin
            # spelled out with "*.example.com".
            base = entry[2:]
            if host.endswith("." + base):
                return True
        elif host == entry:
            return True
    return False
