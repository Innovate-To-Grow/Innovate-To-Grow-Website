"""Answering one MCP request (``initialize``, ``server/discover``, ``tools/list``, ``tools/call``, ``ping``)."""

from apps.core.utils.client_ip import client_ip

from ..tools import all_tools
from ..tools.core.runner import UnknownToolError, run_tool
from . import jsonrpc
from .instructions import INSTRUCTIONS, server_info
from .versions import CLIENT_INFO_META_KEY, MODERN, SUPPORTED, is_modern, negotiate

CAPABILITIES = {"tools": {"listChanged": False}}
# How long a 2026-07-28 client may cache discovery and the tool list (private: it depends on the grant).
LIST_TTL_MS = 300_000


def handle(request, connection, user, method: str, params: dict) -> dict:
    """The result object for ``method``; raises ``jsonrpc.RpcError`` for protocol errors."""
    modern = is_modern(request, params)
    handler = _HANDLERS.get(method)
    if handler is None:
        raise jsonrpc.RpcError(
            jsonrpc.METHOD_NOT_FOUND, f"Method not found: {method}", http_status=404 if modern else 200
        )
    payload = handler(request, connection, user, params)
    if modern:
        payload.setdefault("resultType", "complete")
    return payload


def _initialize(request, connection, user, params):
    client_info = params.get("clientInfo") if isinstance(params.get("clientInfo"), dict) else {}
    connection.touch(client_info=_client_info(client_info))
    return {
        "protocolVersion": negotiate(params.get("protocolVersion")),
        "capabilities": CAPABILITIES,
        "serverInfo": server_info(),
        "instructions": INSTRUCTIONS,
    }


def _discover(request, connection, user, params):
    return {
        "supportedVersions": list(SUPPORTED),
        "capabilities": CAPABILITIES,
        "serverInfo": server_info(),
        "instructions": INSTRUCTIONS,
        "ttlMs": LIST_TTL_MS,
        "cacheScope": "private",
    }


def _ping(request, connection, user, params):
    return {}


def _tools_list(request, connection, user, params):
    tools = [tool.describe() for tool in all_tools() if connection.allows(tool.access)]
    payload = {"tools": tools}
    if is_modern(request, params):
        payload.update(ttlMs=LIST_TTL_MS, cacheScope="private")
    return payload


def _tools_call(request, connection, user, params):
    name = params.get("name")
    arguments = params.get("arguments") or {}
    if not isinstance(name, str) or not isinstance(arguments, dict):
        raise jsonrpc.RpcError(jsonrpc.INVALID_PARAMS, "tools/call needs a tool name and an arguments object.")
    try:
        return run_tool(
            connection=connection,
            user=user,
            request=request,
            name=name,
            arguments=arguments,
            client_name=_client_name(connection, params),
            client_ip=client_ip(request),
        )
    except UnknownToolError:
        raise jsonrpc.RpcError(jsonrpc.INVALID_PARAMS, f"Unknown tool: {name}") from None


def _client_info(info: dict) -> dict:
    return {key: str(info.get(key, ""))[:100] for key in ("name", "title", "version") if info.get(key)}


def _client_name(connection, params) -> str:
    meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
    info = meta.get(CLIENT_INFO_META_KEY) if isinstance(meta.get(CLIENT_INFO_META_KEY), dict) else {}
    info = info or connection.last_client_info or {}
    return str(info.get("title") or info.get("name") or connection.client_name or "")[:200]


_HANDLERS = {
    "initialize": _initialize,
    "server/discover": _discover,
    "ping": _ping,
    "tools/list": _tools_list,
    "tools/call": _tools_call,
}

__all__ = ["MODERN", "handle"]
