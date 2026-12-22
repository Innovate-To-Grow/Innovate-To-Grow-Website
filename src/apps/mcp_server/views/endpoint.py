"""``POST /mcp``: the Streamable HTTP MCP endpoint (stateless, one JSON-RPC message per POST, JSON responses).

GET (a server-to-client stream) and DELETE (ending a session) are refused with 405: the server keeps no sessions and
never pushes. Every request needs a valid bearer token; without one the 401 points the client at OAuth discovery.
"""

import json

from django.http import HttpResponse, JsonResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt

from ..services.oauth.bearer import authenticate, challenge
from ..services.oauth.origins import origin_allowed
from ..services.protocol import RpcError, handle, jsonrpc
from ..services.protocol.versions import SUPPORTED
from ..services.tools.content.assets import UPLOAD_TOOL, max_upload_body_bytes

MAX_BODY_BYTES = 1_000_000


@method_decorator(csrf_exempt, name="dispatch")
class McpEndpointView(View):
    rate_limit_scope = "mcp"
    http_method_names = ["post", "get", "delete", "options"]

    def get(self, request):
        return _not_allowed()

    def delete(self, request):
        return _not_allowed()

    def post(self, request):
        if not origin_allowed(request.headers.get("Origin")):
            return JsonResponse(jsonrpc.error(None, jsonrpc.INVALID_REQUEST, "Origin not allowed."), status=403)
        auth = authenticate(request)
        if auth is None:
            response = JsonResponse(
                {"error": "invalid_token", "error_description": "Sign in to I2G Admin."}, status=401
            )
            response["WWW-Authenticate"] = challenge("invalid_token" if "HTTP_AUTHORIZATION" in request.META else "")
            return response
        connection, user = auth
        connection.touch()
        body = _read_body(request)
        if body is None:
            return _too_large()
        try:
            message = json.loads(body or b"null")
        except (ValueError, UnicodeDecodeError):
            return JsonResponse(jsonrpc.error(None, jsonrpc.PARSE_ERROR, "Invalid JSON."), status=400)
        if len(body) > MAX_BODY_BYTES and not _is_upload(message):
            return _too_large()
        return _answer(request, connection, user, message)


def _read_body(request) -> bytes | None:
    """The body, or None when it is larger than any call may send: ``MAX_BODY_BYTES``, or for a ``cms_upload_asset``
    call (D-4, checked once the body is parsed) its file as base64. Read from the stream, never more than one byte
    past that limit, because ``request.body`` refuses anything over ``DATA_UPLOAD_MAX_MEMORY_SIZE`` (2.5 MB)."""
    limit = max(MAX_BODY_BYTES, max_upload_body_bytes())
    try:
        declared = int(request.META.get("CONTENT_LENGTH") or 0)
    except ValueError:
        declared = 0
    if declared > limit:
        return None
    body = request.read(limit + 1)
    return None if len(body) > limit else body


def _is_upload(message) -> bool:
    if not isinstance(message, dict) or message.get("method") != "tools/call":
        return False
    params = message.get("params")
    return isinstance(params, dict) and params.get("name") == UPLOAD_TOOL


def _too_large():
    return JsonResponse(jsonrpc.error(None, jsonrpc.INVALID_REQUEST, "Request too large."), status=413)


def _answer(request, connection, user, message):
    message_id = message.get("id") if isinstance(message, dict) else None
    try:
        message_id, method, params, is_notification = jsonrpc.validate(message)
        _check_headers(request, method)
        if is_notification:
            return HttpResponse(status=202)
        payload = handle(request, connection, user, method, params)
    except RpcError as exc:
        return JsonResponse(jsonrpc.error(message_id, exc.code, exc.message, exc.data), status=exc.http_status)
    return JsonResponse(jsonrpc.result(message_id, payload))


def _check_headers(request, method: str) -> None:
    """2026-07-28 clients repeat the method in ``Mcp-Method``; a mismatch means a proxy or client bug.

    After ``initialize`` every request carries the revision in ``MCP-Protocol-Version``; one we do not speak is a 400.
    A missing (or empty) header means a 2025-03-26 client, or one that sends the revision in ``_meta``: still served.
    """
    header = request.headers.get("Mcp-Method")
    if header is not None and header != method:
        raise RpcError(jsonrpc.HEADER_MISMATCH, "Mcp-Method does not match the request body.", http_status=400)
    version = request.headers.get("MCP-Protocol-Version")
    if method != "initialize" and version and version not in SUPPORTED:
        raise RpcError(
            jsonrpc.UNSUPPORTED_VERSION,
            f"Unsupported MCP-Protocol-Version: {version[:40]}",
            data={"supported": list(SUPPORTED)},
            http_status=400,
        )


def _not_allowed():
    response = HttpResponse(status=405)
    response["Allow"] = "POST"
    return response
