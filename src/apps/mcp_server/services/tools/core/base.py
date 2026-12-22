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


class ApprovalRequired(Exception):
    """Raised by a write tool, before it changes anything, when this call needs an Admin's approval in I2G Admin
    (``ToolContext.require_approval``). The runner rolls the call back and answers with an approval request. It is a
    signal to the runner, not a ``ToolError`` (``guarded`` lets it through). ``guidance`` is what a connection below
    full access can do instead; the runner adds it to that connection's refusal."""

    def __init__(self, reasons, preview, guidance="", *, access=FULL):
        super().__init__("; ".join(reasons))
        self.reasons = list(reasons)
        self.preview = preview
        self.guidance = guidance
        self.access = access


@dataclass(frozen=True)
class Tool:
    """One MCP tool.

    ``handler(ctx, arguments)`` returns JSON-safe data. ``access`` is the least grant level that may call it
    (``read`` < ``write`` < ``full``). Every ``full`` tool is destructive and runs only once an Admin approved the
    exact call in I2G Admin (``core.approvals``): the first call stores ``preview(ctx, arguments)`` and
    ``approval_reason`` for the Admin, and only a later call with the same arguments, after the approval, runs
    ``handler``. A ``write`` tool asks for the same approval itself when one call is destructive
    (``ctx.require_approval``). ``side_effects`` names effects outside the database (emails, SMS, Sheets) that make a
    call irreversible. ``destructive=False`` declares a writing tool additive only (it creates, never deletes or
    overwrites); any other writing tool is advertised as destructive, as the MCP spec reads ``destructiveHint``.
    ``requires_delivery`` / ``requires_sheet_sync`` name the connection opt-in (full access only) a tool also needs.
    ``open_world`` and ``idempotent`` override the hints derived from ``side_effects`` and ``access`` (a read that
    contacts Google is open-world; no write is idempotent unless it says so). ``single_record`` marks a read of one
    record: it still runs once the Admin's hourly records budget is spent, so a task can finish.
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
    approval_reason: str = ""
    requires_delivery: bool = False
    requires_sheet_sync: bool = False
    open_world: bool | None = None
    idempotent: bool | None = None
    single_record: bool = False
    always_review: bool = False

    def available_to(self, connection) -> bool:
        if self.requires_delivery and not (connection.allow_delivery and connection.allows(FULL)):
            return False
        if self.requires_sheet_sync and not (connection.allow_sheet_sync and connection.allows(FULL)):
            return False
        return connection.allows(self.access)

    @property
    def needs_approval(self) -> bool:
        """Every call needs an Admin's approval first (e.g., uploads at WRITE set always_review)."""
        return self.access == FULL or self.always_review

    def annotations(self) -> dict:
        return {
            "title": self.title,
            "readOnlyHint": self.access == READ,
            "destructiveHint": self.access != READ and self.destructive is not False,
            "idempotentHint": self.access == READ if self.idempotent is None else self.idempotent,
            "openWorldHint": bool(self.side_effects) if self.open_world is None else self.open_world,
        }

    def schema(self) -> dict:
        schema = {"type": "object", "properties": {}, **self.input_schema}
        schema["properties"] = dict(schema.get("properties") or {})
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
