"""Site Settings → MCP Connections: connections, approvals, the call log (with rollback) and "Connect an AI client".

Tokens and authorization codes are deliberately not registered: their tables hold hashes only, and nothing about them
helps an Admin that the connection page does not already show. No MCP page offers a data export.
"""

from .approvals import McpApprovalAdmin
from .call_log import McpCallLogAdmin
from .connections import McpConnectionAdmin

__all__ = ["McpApprovalAdmin", "McpCallLogAdmin", "McpConnectionAdmin"]
