"""The tool framework every family builds on: ``Tool``, the registry, the per-call context, the runner and the
out-of-band approval of destructive calls (``approvals``)."""

from .approvals import TOOL_NOTE as APPROVAL_NOTE
from .base import FULL, READ, WRITE, ApprovalRequired, PermissionDeniedError, Tool, ToolError
from .context import ToolContext
from .registry import all_tools, get_tool, register

__all__ = [
    "APPROVAL_NOTE",
    "FULL",
    "READ",
    "WRITE",
    "ApprovalRequired",
    "PermissionDeniedError",
    "Tool",
    "ToolContext",
    "ToolError",
    "all_tools",
    "get_tool",
    "register",
]
