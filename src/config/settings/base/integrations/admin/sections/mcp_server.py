"""Site Settings → MCP Connections: its sidebar entry and its tab group (Connections | Approvals | Call log | Connect a
client).

The sidebar shows one entry for the group and keeps it highlighted on all four pages; "Connect a client" is a custom
page (``admin:mcp_server_connect``), so it is listed both as a page tab group and beside the three model pages.
"""

from apps.core.utils.access import user_is_admin

CONNECTIONS_PATH = "/admin/mcp_server/mcpconnection/"
APPROVALS_PATH = "/admin/mcp_server/mcpapproval/"
CALL_LOG_PATH = "/admin/mcp_server/mcpcalllog/"
CONNECT_PATH = "/admin/mcp_server/connect/"
CONNECT_PAGE = "mcp_server_connect"

_TAB_ITEMS = [
    {"title": "Connections", "link": CONNECTIONS_PATH},
    {"title": "Approvals", "link": APPROVALS_PATH},
    {"title": "Call log", "link": CALL_LOG_PATH},
    {"title": "Connect a client", "link": CONNECT_PATH},
]

MCP_SERVER_TABS = [
    {"models": ["mcp_server.mcpconnection", "mcp_server.mcpapproval", "mcp_server.mcpcalllog"], "items": _TAB_ITEMS},
    {"page": CONNECT_PAGE, "items": _TAB_ITEMS},
]


def _is_admin(request):
    # Not imported from ``visibility``: that module imports ``tabs``, which imports this one.
    return user_is_admin(request.user)


def is_mcp_page(request):
    return request.path.startswith((CONNECTIONS_PATH, APPROVALS_PATH, CALL_LOG_PATH, CONNECT_PATH))


MCP_SIDEBAR_ITEM = {
    "title": "MCP Connections",
    "link": CONNECTIONS_PATH,
    "permission": _is_admin,
    "active": is_mcp_page,
}
