"""Matching a requested redirect_uri against the client's registered ones, and building the callback URL.

The match is exact (byte for byte), with one exception from RFC 8252: a registered ``http`` URI on a loopback host
matches the same URI on any port, because a native client (Claude Code, Codex) listens on whatever port is free.
The URL handed back is rebuilt from the registered URI's parts (plus, for loopback, the vetted port number), so the
server never redirects to the raw request string.
"""

from urllib.parse import urlencode, urlsplit, urlunsplit

from .urls import issuer

LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
MAX_REDIRECT_LENGTH = 500


def match_redirect_uri(requested: str, registered) -> str | None:
    """The redirect URI to use for ``requested``, rebuilt from the first registered URI it matches, else None."""
    if not requested or len(requested) > MAX_REDIRECT_LENGTH or "#" in requested:
        return None
    for candidate in registered:
        rebuilt = _match(requested, candidate)
        if rebuilt is not None:
            return rebuilt
    return None


def is_loopback(uri: str) -> bool:
    parts = urlsplit(uri)
    return parts.scheme == "http" and parts.hostname in LOOPBACK_HOSTS


def _match(requested: str, registered: str) -> str | None:
    reg = urlsplit(registered)
    if reg.username or reg.password or reg.fragment or "#" in registered:
        return None
    if reg.scheme == "https" and reg.hostname and requested == registered:
        return urlunsplit((reg.scheme, reg.netloc, reg.path, reg.query, ""))
    if not is_loopback(registered):
        return None
    req = urlsplit(requested)
    same = (req.scheme, req.hostname, req.path, req.query) == (reg.scheme, reg.hostname, reg.path, reg.query)
    if not same or req.username or req.password:
        return None
    try:
        port = req.port
    except ValueError:
        return None
    host = f"[{reg.hostname}]" if ":" in reg.hostname else reg.hostname
    netloc = f"{host}:{port}" if port else host
    return urlunsplit(("http", netloc, reg.path, reg.query, ""))


def callback_url(redirect_uri: str, params: dict) -> str:
    """``redirect_uri`` with ``params`` and ``iss`` (RFC 9207, on every authorization response) added to its query.

    Empty values are dropped, except that ``state`` is echoed whenever the client sent one.
    """
    values = {key: value for key, value in params.items() if value}
    values["iss"] = issuer()
    parts = urlsplit(redirect_uri)
    query = urlencode(values)
    if parts.query:
        query = f"{parts.query}&{query}"
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))
