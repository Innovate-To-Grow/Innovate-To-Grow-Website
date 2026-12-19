"""MCP protocol revisions this server speaks.

Clients of the 2025 revisions open with ``initialize``; 2026-07-28 clients are stateless and send the revision with
every request (``MCP-Protocol-Version`` header and ``_meta``). The server keeps no session either way.
"""

MODERN = "2026-07-28"
LEGACY = ("2025-11-25", "2025-06-18", "2025-03-26")
SUPPORTED = (MODERN, *LEGACY)
LATEST_LEGACY = LEGACY[0]

PROTOCOL_META_KEY = "io.modelcontextprotocol/protocolVersion"
CLIENT_INFO_META_KEY = "io.modelcontextprotocol/clientInfo"


def negotiate(requested: str | None) -> str:
    """The revision to answer ``initialize`` with: the client's when we speak it, else our latest 2025 one."""
    return requested if requested in LEGACY else LATEST_LEGACY


def request_version(request, params: dict) -> str | None:
    meta = params.get("_meta") if isinstance(params, dict) else None
    from_meta = meta.get(PROTOCOL_META_KEY) if isinstance(meta, dict) else None
    return request.headers.get("MCP-Protocol-Version") or from_meta


def is_modern(request, params: dict) -> bool:
    return request_version(request, params) == MODERN
