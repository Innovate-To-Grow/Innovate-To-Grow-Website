"""``list_models``: the models of I2G Admin the connection's owner may view over MCP."""

from ...core import Tool, register
from ...core.admin_request import build_admin_request
from ..bridge.exposure import exposed_admins
from ..bridge.guard import guarded, text_arg
from .permissions import admin_permissions, effective, generic_inlines


@guarded
def list_models(ctx, arguments: dict) -> dict:
    app = (text_arg(arguments, "app", required=False) or "").strip().lower()
    query = (text_arg(arguments, "query", required=False) or "").strip().lower()
    request = build_admin_request(ctx, method="GET")
    found = []
    for model, model_admin in exposed_admins():
        opts = model._meta
        if app and opts.app_label != app:
            continue
        names = f"{opts.label} {opts.verbose_name} {opts.verbose_name_plural} {opts.app_config.verbose_name}"
        if query and query not in names.lower():
            continue
        permissions = admin_permissions(model, model_admin, request)
        if not permissions["view"]:
            continue
        found.append(
            {
                "model": opts.label,
                "verbose_name": str(opts.verbose_name),
                "verbose_name_plural": str(opts.verbose_name_plural),
                "app": str(opts.app_config.verbose_name),
                "permissions": permissions,
                "effective_permissions": effective(
                    permissions, ctx.connection, inline_writes=generic_inlines(model_admin, request)
                ),
            }
        )
    return {"count": len(found), "models": found}


LIST_MODELS = Tool(
    name="list_models",
    title="List admin models",
    description=(
        "List the I2G Admin models you can reach, with what you may do with each (view, add, change, delete; "
        "can_write false means read-only over MCP). Use the model label with describe_model before searching or "
        "changing records."
    ),
    handler=list_models,
    input_schema={
        "properties": {
            "app": {"type": "string", "description": 'Only models of this app label, e.g. "event".'},
            "query": {"type": "string", "description": "Only models whose label or name contains this text."},
        }
    },
)

register(LIST_MODELS)
