"""Review a selection of rollback calls using the Admin call log's visibility and ordering."""

from ...audit.rollback import open_changes, roll_back_batch
from ...tools.admin.related.selection import selected_rows
from ..framework.registry import ADMIN_SELECTION, Plan, register_operation
from .rollback import _state

MODEL = "mcp_server.McpCallLog"


@register_operation(
    "rollback.selected",
    "Roll back selected visible calls, newest first. Calls that cannot be undone or conflict are skipped.",
    MODEL,
    permission="view",
    fields={"pks": ADMIN_SELECTION},
    actions=("roll_back_selected",),
)
def selected(inv):
    _, queryset = selected_rows(inv.ma, inv.request, inv.params["pks"], permission="view", limit=None)
    calls = list(queryset.order_by("-created_at", "pk"))
    reviewed = []
    for call in calls:
        state = _state(open_changes(call), lock=False) if call.can_roll_back else None
        reviewed.append({"call_id": str(call.pk), "can_roll_back": call.can_roll_back, "state": state})
    inv.ctx.bind_state(reviewed)

    def commit():
        done, skipped = roll_back_batch(calls, actor=inv.ctx.user)
        return {"rolled_back_count": done, "skipped": skipped}

    return Plan(
        {
            "calls": [
                {
                    "call_id": str(call.pk),
                    "tool": call.tool,
                    "actor_id": str(call.actor_id) if call.actor_id else None,
                    "can_roll_back": entry["can_roll_back"],
                    "current_conflicts": len(entry["state"]["conflicts"]) if entry["state"] else 0,
                }
                for call, entry in zip(calls, reviewed, strict=True)
            ],
            "skip_conflicts": True,
        },
        commit,
    )
