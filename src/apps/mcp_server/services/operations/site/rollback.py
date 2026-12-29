"""Review and undo reversible MCP calls visible in the Admin call log."""

from django.core.exceptions import ValidationError

from apps.mcp_server.models import McpCallLog

from ...audit.conflicts import RollbackError, current_row, find_conflicts
from ...audit.display import rollback_plan
from ...audit.revisions import review_rows
from ...audit.rollback import open_changes, rollback_call
from ...tools.core import ToolError
from ...tools.core.admin_request import require_permission
from ..framework.registry import FLAG, PK, Plan, register_operation

LOOKUP = "rollback.calls"
ROLLBACK = "rollback.apply"
OVERWRITE_PHRASE = "overwrite later changes"
LIMIT = 25
MAX_OFFSET = 10000


def overwrite_requested(approval):
    return (
        approval.tool == "execute_admin_operation"
        and approval.preview.get("operation") == ROLLBACK
        and approval.preview.get("overwrite_later_changes") is True
    )


def _calls(inv):
    return (
        inv.ma.get_queryset(inv.request)
        .filter(
            status=McpCallLog.Status.SUCCESS,
            reversibility__in=(McpCallLog.Reversibility.FULL, McpCallLog.Reversibility.PARTIAL),
            rolled_back_at__isnull=True,
            changes__rolled_back_at__isnull=True,
            changes__isnull=False,
        )
        .distinct()
    )


def _target(inv):
    try:
        call = _calls(inv).filter(pk=inv.params["call_id"]).first()
    except ValidationError:
        call = None
    if call is None:
        raise ToolError("No reversible call with that ID is available to this Admin.")
    require_permission(inv.ma, inv.request, "view", call)
    return call


def _summary(call):
    return {
        "call_id": str(call.pk),
        "tool": call.tool,
        "actor_id": str(call.actor_id) if call.actor_id else None,
        "connection_id": str(call.connection_id) if call.connection_id else None,
        "executed_at": call.created_at.isoformat(),
        "reversibility": call.reversibility,
    }


def _details(changes):
    plan = [{k: v for k, v in row.items() if k != "object"} for row in rollback_plan(changes)]
    conflicts = [{k: v for k, v in row.items() if k not in {"object", "change"}} for row in find_conflicts(changes)]
    return plan, sorted(conflicts, key=lambda row: (row["model"], row["pk"], row["reason"]))


def _state(changes, *, lock):
    plan, conflicts = _details(changes)
    keys = {(row["model"], row["pk"]) for row in [*plan, *conflicts]}
    rows = [row for model, pk in sorted(keys) if (row := current_row({"model": model, "pk": pk})) is not None]
    reviewed_rows = review_rows(rows, lock=lock)
    if lock:
        plan, conflicts = _details(changes)
    return {"plan": plan, "conflicts": conflicts, "current_rows": reviewed_rows}


@register_operation(
    LOOKUP,
    "Find reversible MCP calls visible in the Admin call log, or inspect one call’s rollback effects.",
    "mcp_server.McpCallLog",
    permission="view",
    fields={"call_id": PK, "offset": {"type": "integer", "minimum": 0, "maximum": MAX_OFFSET}},
    optional=("call_id", "offset"),
    read=True,
)
def lookup(inv):
    if "call_id" in inv.params:
        call = _target(inv)
        plan, conflicts = _details(open_changes(call))
        inv.ctx.count_rows(1 + len(plan) + len(conflicts))
        return Plan({**_summary(call), "rollback_plan": plan, "conflicts": conflicts})
    offset = inv.params.get("offset", 0)
    calls = list(_calls(inv).order_by("-created_at", "pk")[offset : offset + LIMIT + 1])
    inv.ctx.count_rows(min(len(calls), LIMIT))
    return Plan(
        {
            "calls": [_summary(call) for call in calls[:LIMIT]],
            "next_offset": offset + LIMIT if len(calls) > LIMIT and offset + LIMIT <= MAX_OFFSET else None,
        }
    )


@register_operation(
    ROLLBACK,
    "Roll back an MCP call after Admin review. Overwriting later changes requires separate typed approval.",
    "mcp_server.McpCallLog",
    permission="view",
    fields={"call_id": PK, "overwrite_later_changes": FLAG},
    optional=("overwrite_later_changes",),
    routes=("mcp_server_mcpcalllog_roll_back_call",),
)
def apply(inv):
    call = _target(inv)
    state = _state(open_changes(call), lock=False)
    overwrite = inv.params.get("overwrite_later_changes", False)
    if state["conflicts"] and not overwrite:
        raise ToolError(
            "Later changes conflict with this rollback. Inspect rollback.calls before requesting overwrite."
        )
    if overwrite and not state["conflicts"]:
        raise ToolError("There are no conflicts to overwrite. Request a regular rollback.")
    if not state["plan"]:
        raise ToolError("This call has no recorded changes to roll back.")
    inv.ctx.bind_state(state)

    def validate(changes):
        if _state(changes, lock=True) != state:
            raise ToolError("The rollback effects changed. Request a fresh review in I2G Admin.")

    def commit():
        try:
            result = rollback_call(call, actor=inv.ctx.user, force=overwrite, validate=validate)
        except RollbackError as exc:
            raise ToolError("This call could not be rolled back. Review the call in I2G Admin.") from exc
        if not result["rolled_back"]:
            raise ToolError("Later changes conflict with this rollback. Request a fresh review in I2G Admin.")
        return {"call_id": str(call.pk), "rolled_back": True, "restored_count": len(result["restored"])}

    return Plan(
        {
            **_summary(call),
            "rollback_plan": state["plan"],
            "conflicts": state["conflicts"],
            "overwrite_later_changes": overwrite,
        },
        commit,
    )
