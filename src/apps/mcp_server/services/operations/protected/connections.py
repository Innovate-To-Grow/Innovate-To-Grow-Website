"""End one of the requesting owner's MCP grants after signed-in approval."""

from django.core.exceptions import ValidationError

from apps.mcp_server.models import McpConnection

from ...tools.core import ToolError
from ...tools.core.admin_request import require_permission
from ..framework.registry import PK, Plan, register_operation

CONNECTION_MODEL = "mcp_server.McpConnection"


@register_operation(
    "connection.revoke",
    "Revoke one of your MCP connections. Find the named grant with mcp_server.McpConnection.records.",
    CONNECTION_MODEL,
    permission="view",
    fields={"connection_id": PK},
    routes=("mcp_server_mcpconnection_revoke_connection",),
)
def revoke(inv):
    try:
        target = (
            McpConnection.objects.select_for_update().filter(pk=inv.params["connection_id"], owner=inv.ctx.user).first()
        )
    except ValidationError:
        target = None
    if target is None:
        raise ToolError("No MCP connection with that ID belongs to this Admin.")
    require_permission(inv.ma, inv.request, "view", target)
    if not target.is_active:
        raise ToolError("This MCP connection has already ended.")

    preview = {
        "connection_id": str(target.pk),
        "name": target.name,
        "client_name": target.client_name,
        "access_level": target.access_level,
        "expires_at": target.expires_at,
        "ends_current_connection": target.pk == inv.ctx.connection.pk,
    }
    # Activity can continue between review and replay. Bind the identity and permissions of the reviewed grant.
    inv.ctx.bind_state(
        {
            **preview,
            "client_id": target.client_id,
            "allow_delivery": target.allow_delivery,
            "allow_sheet_sync": target.allow_sheet_sync,
        }
    )

    def commit():
        if not target.revoke(by=inv.ctx.user, reason="Revoked through MCP after I2G Admin approval"):
            raise ToolError("This MCP connection has already ended.")
        inv.ma.log_change(inv.request, target, "Revoked through MCP after I2G Admin approval.")
        return {"connection_id": str(target.pk), "status": "revoked"}

    return Plan(preview, commit)
