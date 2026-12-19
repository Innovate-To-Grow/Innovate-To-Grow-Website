"""What a tool is: its MCP description, the access it needs and the function that runs it."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

READ = "read"
WRITE = "write"
FULL = "full"


class ToolError(Exception):
    """A refusal or failure the AI should read and can act on (bad input, not found, no permission).

    It becomes a tool result with ``isError: true`` and the message as its text, never a protocol error.
    """


class PermissionDeniedError(ToolError):
    """The connection's owner may not do this in I2G Admin, or the grant's access level does not cover it."""


@dataclass(frozen=True)
class Tool:
    """One MCP tool.

    ``handler(ctx, arguments)`` returns JSON-safe data. ``access`` is the least grant level that may call it
    (``read`` < ``write`` < ``full``). A tool with ``preview`` is destructive: the first call returns
    ``preview(ctx, arguments)`` and a one-time confirmation code, and only a second call with the same arguments plus
    that code runs ``handler``. ``side_effects`` names effects outside the database (emails, SMS, Sheets) that make a
    call irreversible. ``destructive=False`` declares a writing tool additive only (it creates, never deletes or
    overwrites); any other writing tool is advertised as destructive, as the MCP spec reads ``destructiveHint``.
    """

    name: str
    title: str
    description: str
    handler: Callable[[Any, dict], Any]
    input_schema: dict = field(default_factory=lambda: {"type": "object", "properties": {}})
    access: str = READ
    preview: Callable[[Any, dict], Any] | None = None
    side_effects: str = ""
    destructive: bool | None = None
    requires_delivery: bool = False

    def available_to(self, connection) -> bool:
        if self.requires_delivery and not (connection.allow_delivery and connection.allows(FULL)):
            return False
        return connection.allows(self.access)

    @property
    def needs_confirmation(self) -> bool:
        return self.preview is not None

    def annotations(self) -> dict:
        return {
            "title": self.title,
            "readOnlyHint": self.access == READ,
            "destructiveHint": self.access != READ and self.destructive is not False,
            "idempotentHint": self.access == READ,
            "openWorldHint": bool(self.side_effects),
        }

    def schema(self) -> dict:
        schema = {"type": "object", "properties": {}, **self.input_schema}
        schema["properties"] = dict(schema.get("properties") or {})
        if self.needs_confirmation:
            schema["properties"]["confirmation_code"] = {
                "type": "string",
                "description": (
                    "Leave out on the first call: it returns a preview and a code. Show the preview to the user, and "
                    "only after they agree call again with the same arguments plus this code."
                ),
            }
        schema.setdefault("additionalProperties", False)
        return schema

    def describe(self) -> dict:
        """The ``tools/list`` entry."""
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "inputSchema": self.schema(),
            "annotations": self.annotations(),
        }
