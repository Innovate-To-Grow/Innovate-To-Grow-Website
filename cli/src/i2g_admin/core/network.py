"""Reporting a request that got no HTTP answer (refused, reset, DNS failure, timeout) as one line.

Such a failure must never reach Typer as a traceback: a traceback's locals hold the request headers, so they would
print the admin bearer token. The message names only the server's origin and the exception's type, because an
exception's own text can quote the request (``InvalidHeader`` quotes a malformed Authorization header). The extra
``--debug`` detail is the text of connection failures and timeouts only, which urllib3 writes from the host, port,
path and socket error.
"""

from urllib.parse import urlsplit

import requests

from .errors import CliError


class NetworkError(CliError):
    """The backend gave no HTTP answer to a request."""

    def __init__(self, message: str, detail: str):
        super().__init__(message)
        self.detail = detail


def network_error(exc: requests.RequestException) -> NetworkError:
    origin = _origin(getattr(exc, "request", None))
    kind = type(exc).__name__
    if isinstance(exc, requests.Timeout):
        message = f"The request to {origin} timed out ({kind}). Retry, or raise --connect-timeout / --read-timeout."
    elif isinstance(exc, requests.ConnectionError):
        message = f"Could not connect to {origin} ({kind}). Check the base URL and your network, then retry."
    else:
        message = f"The request to {origin} failed ({kind})."
    detail = str(exc) if isinstance(exc, requests.ConnectionError | requests.Timeout) else kind
    return NetworkError(message, detail)


def _origin(request) -> str:
    """``scheme://host[:port]`` of the request, without any user name or password; or "the server"."""
    parts = urlsplit(str(getattr(request, "url", "") or ""))
    host = parts.netloc.rpartition("@")[2]
    return f"{parts.scheme}://{host}" if parts.scheme and host else "the server"
