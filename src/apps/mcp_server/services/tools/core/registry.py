"""The tool registry: every family module registers its tools at import (``services.tools`` imports them all)."""

from .base import Tool

_TOOLS: dict[str, Tool] = {}


def register(*tools: Tool) -> None:
    for tool in tools:
        if tool.name in _TOOLS and _TOOLS[tool.name] is not tool:
            raise ValueError(f"MCP tool '{tool.name}' is registered twice.")
        _TOOLS[tool.name] = tool


def get_tool(name: str) -> Tool | None:
    return _TOOLS.get(name)


def all_tools() -> list[Tool]:
    """Every tool, in a stable order (clients cache the list)."""
    return [_TOOLS[name] for name in sorted(_TOOLS)]
