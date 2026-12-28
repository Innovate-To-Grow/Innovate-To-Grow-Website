"""Revoke the same grants an Admin may manage in the browser."""

from urllib.parse import urlsplit

from django.core.exceptions import ValidationError

from ...tools.admin.related.selection import selected_rows
from ...tools.core import ToolError
from ..framework.registry import ADMIN_SELECTION, PK, Plan, register_operation

CONNECTION_MODEL = "mcp_server.McpConnection"
REVOKE_REASON = "Revoked through MCP after I2G Admin approval"


def owner_and_client(connection):
    return {"owner_label": str(connection.owner), "client_host": urlsplit(connection.client_id).hostname or ""}


def targets(inv, ids):
    try:
        _, queryset = selected_rows(inv.ma, inv.request, ids, permission="view", limit=None)
    except ValidationError as exc:
        raise ToolError("Choose a valid MCP connection ID.") from exc
    return list(queryset.select_related("owner").order_by("pk"))


def review(inv, selected):
    previews = [
        {
            "connection_id": str(target.pk),
            "name": target.name,
            "client_name": target.client_name,
            **owner_and_client(target),
            "access_level": target.access_level,
            "allow_delivery": target.allow_delivery,
            "allow_sheet_sync": target.allow_sheet_sync,
            "expires_at": target.expires_at,
            "revoked_at": target.revoked_at,
            "ends_current_connection": target.pk == inv.ctx.connection.pk,
        }
        for target in selected
    ]
    # Activity can continue between review and replay. Bind grant identity, authority and prior revocation.
    inv.ctx.bind_state(
        [
            {**shown, "client_id": target.client_id, "owner_id": str(target.owner_id)}
            for shown, target in zip(previews, selected, strict=True)
        ]
    )
    return previews


def revoke_target(inv, target):
    changed = target.revoke(by=inv.ctx.user, reason=REVOKE_REASON)
    if changed:
        inv.ma.log_change(inv.request, target, f"{REVOKE_REASON}.")
    return changed


@register_operation(
    "connection.revoke",
    "Revoke an MCP connection visible to you in Admin. Find it with mcp_server.McpConnection.records.",
    CONNECTION_MODEL,
    permission="view",
    fields={"connection_id": PK},
    routes=("mcp_server_mcpconnection_revoke_connection",),
)
def revoke(inv):
    selected = targets(inv, [inv.params["connection_id"]])
    target = selected[0]
    if target.is_revoked:
        raise ToolError("This MCP connection has already ended.")
    preview = review(inv, selected)[0]

    def commit():
        if not revoke_target(inv, target):
            raise ToolError("This MCP connection has already ended.")
        return {"connection_id": str(target.pk), "status": "revoked"}

    return Plan(preview, commit)


@register_operation(
    "connection.revoke_selected",
    "Revoke a list of MCP connections visible to you in Admin.",
    CONNECTION_MODEL,
    permission="view",
    fields={"connection_ids": ADMIN_SELECTION},
    actions=("revoke_selected",),
)
def revoke_selected(inv):
    selected = targets(inv, inv.params["connection_ids"])
    rows = review(inv, selected)

    def commit():
        revoked = [str(target.pk) for target in selected if revoke_target(inv, target)]
        return {"revoked": len(revoked), "connection_ids": revoked, "already_revoked": len(selected) - len(revoked)}

    return Plan(
        {"connections": rows, "selected": len(rows), "will_revoke": sum(not target.is_revoked for target in selected)},
        commit,
    )
