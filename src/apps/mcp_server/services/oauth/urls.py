"""The public URLs of the MCP server and its authorization server, all from ``settings.BACKEND_URL``.

They must be byte-for-byte stable (clients compare the issuer, the resource and the metadata URLs as strings), so
they are never built from the request's Host header. In production that is https://api.i2g.ucmerced.edu.
"""

from django.conf import settings

MCP_PATH = "/mcp"
SCOPE = "mcp"


def issuer() -> str:
    return (settings.BACKEND_URL or "http://localhost:8000").rstrip("/")


def resource_url() -> str:
    """The canonical MCP URL: what users paste into a client, the token audience and the PRM ``resource``."""
    return issuer() + MCP_PATH


def protected_resource_metadata_url() -> str:
    return issuer() + "/.well-known/oauth-protected-resource" + MCP_PATH


def authorization_server_metadata_url() -> str:
    return issuer() + "/.well-known/oauth-authorization-server"


def endpoint(path: str) -> str:
    """An absolute URL on the issuer, e.g. ``endpoint("/mcp/oauth/token")``."""
    return issuer() + path
