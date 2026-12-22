"""Client ID Metadata Documents: how an MCP client identifies itself without registering first.

The client_id is an https URL on a known AI vendor's host (claude.ai, chatgpt.com); the JSON document served there
lists the client's name and redirect URIs. There is no dynamic registration, so the host allowlist is what decides
which clients may ask an Admin for a grant at all; everything else comes from the vendor's own document. Even so, a
document may only send codes back to its own host (https) or to the user's machine (http loopback, for native
clients such as Claude Code), so a stray file on a vendor host cannot route an Admin's grant anywhere else.

The fetch goes through the SSRF guard (public IPs only, IP-pinned connections), accepts no redirect (the document must
live at exactly its own client_id), waits at most 5 seconds and reads at most 64 KB. Good documents are cached for ten
minutes, so a burst of authorizations does not refetch them.
"""

import hashlib
import http.client
import json
import re
from contextlib import closing
from dataclasses import dataclass
from urllib.parse import urlsplit

from django.conf import settings
from django.core.cache import cache

from apps.cms.services.news.url_guard import GuardedHTTPSConnection, read_bounded_response

from .errors import UntrustedRequestError
from .redirects import is_loopback

DEFAULT_CLIENT_HOSTS = frozenset({"claude.ai", "chatgpt.com"})
FETCH_TIMEOUT_SECONDS = 5
MAX_DOCUMENT_BYTES = 64 * 1024
CACHE_SECONDS = 600
MAX_URL_LENGTH = 500
CACHE_PREFIX = "mcp-oauth-cimd:"
# Vendor hosts sit behind bot filters that refuse urllib's default "Python-urllib" agent.
USER_AGENT = "I2G-Admin-MCP/1.0 (OAuth client metadata fetch)"


@dataclass(frozen=True)
class OAuthClient:
    client_id: str
    name: str
    redirect_uris: tuple[str, ...]

    @property
    def host(self) -> str:
        return urlsplit(self.client_id).hostname or ""


def client_hosts() -> frozenset[str]:
    """The hosts whose metadata documents we accept (``settings.MCP_OAUTH_CLIENT_HOSTS`` overrides the default)."""
    configured = getattr(settings, "MCP_OAUTH_CLIENT_HOSTS", None)
    if configured is None:
        return DEFAULT_CLIENT_HOSTS
    return frozenset(host.lower() for host in configured)


def validate_client_id(client_id: str) -> tuple[str, str]:
    """Select a configured server and a separate origin-form path for one HTTPS request."""
    if not client_id or len(client_id) > MAX_URL_LENGTH:
        raise UntrustedRequestError("The client_id is missing or too long.")
    match = re.fullmatch(r"https://([a-z0-9.-]+)(?::443)?(/[a-z0-9._~!$&'()*+,;=:@/-]+)", client_id, re.ASCII | re.I)
    if not match:
        raise UntrustedRequestError(
            "The client_id must be an https metadata URL without credentials, query or fragment."
        )
    hostname, path = match.groups()
    # Never connect to a host supplied by the request. Select it from the deployment's allowlist.
    host = next((allowed for allowed in client_hosts() if allowed == hostname.lower()), None)
    if host is None:
        raise UntrustedRequestError("This client is not allowed to connect to I2G Admin.")
    if any(segment in ("", ".", "..") for segment in path[1:].split("/")):
        raise UntrustedRequestError("The client_id must name a metadata document path.")
    return host, path


def load_client(client_id: str) -> OAuthClient:
    """The validated client behind ``client_id``, from the cache or a fresh fetch of its metadata document."""
    host, path = validate_client_id(client_id)
    key = CACHE_PREFIX + hashlib.sha256(client_id.encode("utf-8")).hexdigest()
    cached = cache.get(key)
    if isinstance(cached, dict):
        return _client(cached)
    record = parse_document(client_id, fetch_document(host, path))
    cache.set(key, record, CACHE_SECONDS)
    return _client(record)


def fetch_document(host: str, path: str):
    """Fetch only from the selected HTTPS origin. Reject redirects before making another request."""
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    try:
        with closing(GuardedHTTPSConnection(host, 443, timeout=FETCH_TIMEOUT_SECONDS)) as connection:
            connection.request("GET", path, headers=headers)
            with connection.getresponse() as response:
                if 300 <= response.status < 400:
                    raise UntrustedRequestError("The client metadata document redirected elsewhere.")
                if response.status != 200:
                    raise UntrustedRequestError("The client metadata document could not be fetched.")
                body = read_bounded_response(response, max_bytes=MAX_DOCUMENT_BYTES, label="Client metadata")
        return json.loads(body)
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise UntrustedRequestError("The client metadata document could not be fetched.") from exc


def parse_document(client_id: str, document) -> dict:
    """The parts of a metadata document we use, after checking it describes exactly this client.

    The document's ``token_endpoint_auth_method`` is ignored: every client is treated as public (PKCE, no secret).
    """
    if not isinstance(document, dict) or document.get("client_id") != client_id:
        raise UntrustedRequestError("The client metadata document does not match its client_id.")
    redirect_uris = document.get("redirect_uris")
    if not isinstance(redirect_uris, list) or not redirect_uris:
        raise UntrustedRequestError("The client metadata document lists no redirect URIs.")
    if not all(isinstance(uri, str) and uri for uri in redirect_uris):
        raise UntrustedRequestError("The client metadata document has an invalid redirect URI.")
    host = urlsplit(client_id).hostname
    if not all(_own_redirect(uri, host) for uri in redirect_uris):
        raise UntrustedRequestError("The client metadata document lists a redirect URI off the client's own host.")
    name = document.get("client_name")
    if not isinstance(name, str) or not name.strip():
        name = urlsplit(client_id).hostname or client_id
    return {"client_id": client_id, "name": name.strip()[:200], "redirect_uris": list(redirect_uris)}


def _own_redirect(uri: str, host: str | None) -> bool:
    """An https URI on the client_id's own host (default port, no credentials), or an http loopback URI."""
    if is_loopback(uri):
        return True
    parts = urlsplit(uri)
    try:
        port = parts.port
    except ValueError:
        return False
    plain = not (parts.username or parts.password) and port in (None, 443)
    return parts.scheme == "https" and plain and parts.hostname == host


def _client(record: dict) -> OAuthClient:
    return OAuthClient(record["client_id"], record["name"], tuple(record["redirect_uris"]))
