"""Dummy tools for the runner and protocol tests, registered only inside ``registered()``.

``rename_me`` writes for real (the connection owner's first name, recorded as an ``McpChange``) so the tests can see
both the audit row and whether the transaction rolled back. Its arguments steer it: ``fail`` raises a ``ToolError``
(``"tool"``), a ``PermissionDeniedError`` (``"denied"``) or a crash (``"crash"``) after the write; ``partial`` and
``side_effect`` mark the call as only partly reversible. ``destroy`` (full access) and ``guarded_rename`` (a write
that asks for an approval when the new name is Eve or Mallory) do the same once an Admin approved the call.
"""

from contextlib import contextmanager
from unittest.mock import patch

from apps.mcp_server.services.audit.snapshots import reload_rows
from apps.mcp_server.services.tools.core import FULL, WRITE, PermissionDeniedError, Tool, ToolError, registry


def _echo(ctx, arguments):
    return {"echo": arguments, "user": ctx.user.email}


def _rename(ctx, arguments):
    member = ctx.user
    pending = ctx.begin_change("update", "authn.member", [member], object_pk=member.pk, object_repr=str(member))
    member.first_name = arguments.get("name", "Renamed")
    member.save(update_fields=["first_name"])
    ctx.finish_change(pending, reload_rows([member]))
    if arguments.get("partial"):
        ctx.mark_partial()
    if arguments.get("side_effect"):
        ctx.note_side_effect("Emailed the member.")
    failure = arguments.get("fail")
    if failure == "tool":
        raise ToolError("That name is not allowed.")
    if failure == "denied":
        raise PermissionDeniedError("I2G Admin does not allow you to change this member.")
    if failure == "crash":
        raise RuntimeError("database exploded")
    return {"renamed": member.first_name}


def _notify(ctx, arguments):
    ctx.note_side_effect("Sent an SMS.")
    return "sent"


def _big(ctx, arguments):
    return {"blob": "x" * int(arguments.get("size", 100_000))}


def _records(ctx, arguments):
    rows = int(arguments.get("rows", 1))
    ctx.count_rows(rows)
    return {"results": [{"pk": index} for index in range(rows)]}


def _preview_delete(ctx, arguments):
    return {"would_rename": arguments.get("name")}


def _guarded_rename(ctx, arguments):
    """A write whose call needs an approval only when it renames the owner to Eve or Mallory (Mallory's request also
    says what works without one)."""
    name = arguments.get("name")
    if name in ("Eve", "Mallory"):
        guidance = "Rename the owner to someone else instead." if name == "Mallory" else ""
        ctx.require_approval([f"Renames the owner to {name}."], {"would_rename": name}, guidance=guidance)
    return _rename(ctx, arguments)


# The runner refuses an argument a tool's schema does not declare, so each dummy declares the ones it reads.
RENAME_ARGS = {
    "properties": {
        "name": {"type": "string"},
        "fail": {"type": "string", "enum": ["tool", "denied", "crash"]},
        "partial": {"type": "boolean"},
        "side_effect": {"type": "boolean"},
    }
}
ECHO = Tool("echo", "Echo", "Returns its arguments.", _echo, {"properties": {"text": {"type": "string"}}})
RENAME = Tool("rename_me", "Rename me", "Renames the owner.", _rename, RENAME_ARGS, access=WRITE)
GUARDED = Tool(
    "guarded_rename", "Guarded rename", "Renames; Eve needs an approval.", _guarded_rename, RENAME_ARGS, access=WRITE
)
NOTIFY = Tool("notify", "Notify", "Sends an SMS.", _notify, access=WRITE, side_effects="SMS")
BIG = Tool("big", "Big", "Returns a lot of text.", _big, {"properties": {"size": {"type": "integer"}}})
RECORDS_ARGS = {"properties": {"rows": {"type": "integer"}}}
RECORDS = Tool(
    "records", "Records", "Returns records (counted against the hourly records budget).", _records, RECORDS_ARGS
)
DESTROY = Tool(
    "destroy", "Destroy", "Renames after an approval.", _rename, RENAME_ARGS, access=FULL, preview=_preview_delete
)
ALL = (ECHO, RENAME, GUARDED, NOTIFY, BIG, RECORDS, DESTROY)


@contextmanager
def registered(*tools):
    """Only ``tools`` (default: all the dummies) are registered while the block runs."""
    with patch.dict(registry._TOOLS, {tool.name: tool for tool in tools or ALL}, clear=True):
        yield
