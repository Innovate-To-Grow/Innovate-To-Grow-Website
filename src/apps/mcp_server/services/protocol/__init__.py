"""The MCP wire protocol (Streamable HTTP, stateless, JSON responses): versions, JSON-RPC framing, dispatch."""

from .dispatch import handle
from .jsonrpc import RpcError

__all__ = ["RpcError", "handle"]
