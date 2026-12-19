"""Site Settings → MCP Connections: connections, the call log (with rollback) and "Connect an AI client".

Tokens, authorization codes and confirmation codes are deliberately not registered: their tables hold hashes only,
and nothing about them helps an Admin that the connection page does not already show.
"""

from .call_log import McpCallLogAdmin
from .connections import McpConnectionAdmin

__all__ = ["McpCallLogAdmin", "McpConnectionAdmin"]
