"""Server-side grant diagnostics and action discovery, distinct from any client's cached tool list."""

from django.core.exceptions import PermissionDenied

from ...oauth.urls import SCOPE, resource_url
from ...tools.admin.bridge.guard import guarded, int_arg, text_arg
from ...tools.admin.bridge.lookup import load_object
from ...tools.core import PermissionDeniedError, ToolError, all_tools, get_tool
from .paths import actions, adapter, catalog, direct, registered
from .registry import OPERATIONS


def whoami(ctx, arguments):
    from ...protocol.instructions import server_info

    grant = ctx.connection
    return {
        "admin_id": str(ctx.user.pk),
        "admin": ctx.user.get_full_name(),
        "client": grant.client_name,
        "server": server_info(),
        "resource": resource_url(),
        "oauth_scopes": [SCOPE],
        "access": grant.access_level,
        "allow_delivery": grant.allow_delivery,
        "allow_sheet_sync": grant.allow_sheet_sync,
        "expires_at": grant.expires_at,
        "tools": [tool.name for tool in all_tools() if tool.available_to(grant)],
        "permissions": "Use describe_model with a pk for the effective object permissions. Full writes require approval in I2G Admin.",
    }


@guarded
def list_actions(ctx, arguments):
    model, ma = registered(text_arg(arguments, "model"))
    return {"model": model._meta.label, "actions": list(actions(ctx, model, ma))}


@guarded
def describe_action(ctx, arguments):
    name = text_arg(arguments, "action")
    for item in list_actions(ctx, arguments)["actions"]:
        if item["name"] == name:
            if op := OPERATIONS.get(item.get("operation")):
                item["parameters"] = op.schema
            elif tool := get_tool(item["tool"]):
                item["parameters"] = tool.schema()
            return item
    raise ToolError("Action not available for this model and administrator.")


@guarded
def capabilities(ctx, arguments):
    name = text_arg(arguments, "model", required=False)
    label = registered(name)[0]._meta.label if name else None
    app = (text_arg(arguments, "app", required=False) or "").strip().lower() or None
    query = (text_arg(arguments, "query", required=False) or "").strip().lower() or None
    if label and (app or query):
        raise ToolError("Filter Admin navigation by app or query without a model.")
    pk = text_arg(arguments, "pk", required=False)
    obj = None
    if pk:
        if not label:
            raise ToolError("A model is required with pk.")
        from ...tools.core.admin_request import build_admin_request

        obj = load_object(registered(label)[1], build_admin_request(ctx, method="GET"), pk)
    items = []
    for op in sorted(OPERATIONS.values(), key=lambda op: op.name):
        if label and op.model != label:
            continue
        try:
            ma, request = op.admin(ctx)
            if obj is not None and {"pk", "pks"} & op.schema["properties"].keys():
                op.check_target(ma, request, obj)
        except (PermissionDenied, PermissionDeniedError):
            continue
        items.append(adapter(op, ctx))
    offset = int_arg(arguments, "offset", default=0, low=0, high=100000)
    return {
        **catalog(ctx, label, obj, app=app, query=query),
        "operations": items[offset : offset + 100],
        "total": len(items),
        "next_offset": offset + 100 if offset + 100 < len(items) else None,
    }


@guarded
def describe(ctx, arguments):
    from ...tools.admin.catalog.admin_parts import inlines, list_filters
    from ...tools.admin.records.admin_filters import options
    from ..adapters.forms import describe_form, save
    from ..adapters.members import CONTACTS, contacts
    from ..protected.records import columns, projection_columns, records, search_fields
    from ..site.configuration import configure, describe_config

    name = text_arg(arguments, "operation")
    if tool := get_tool(name):
        return {**direct(tool, ctx), "parameters": tool.schema(), "title": tool.title, "description": tool.description}
    op = OPERATIONS.get(name)
    if op is None:
        raise ToolError("Unknown operation. See list_admin_capabilities.")
    ma, request = op.admin(ctx)
    result = {**adapter(op, ctx), "parameters": op.schema, "permission": op.permission}
    pk = text_arg(arguments, "pk", required=False)
    obj = None
    if pk:
        if not {"pk", "pks"} & op.schema["properties"].keys():
            raise ToolError("This operation has no record target. Omit pk.")
        obj = load_object(ma, request, pk)
        op.check_target(ma, request, obj)
    if op.prepare is records:
        keys = set(columns(ma.model))
        result.update(
            columns=projection_columns(ma.model),
            admin_filters=options(ma, request),
            list_filter=[item for item in list_filters(ma.model, ma, request) if item["field"] in keys],
            ordering=[str(key) for key in (ma.get_ordering(request) or ma.model._meta.ordering or ())],
            search_fields=search_fields(ma, request),
        )
    if op.prepare is configure and (obj or op.permission == "add"):
        result.update(describe_config(ma, request, obj))
    if op.prepare in {save, contacts} and (obj or op.permission == "add"):
        result["fields"] = describe_form(ma, request, obj)
        if op.prepare is contacts:
            result["inlines"] = inlines(ma, request, obj, reviewed=CONTACTS)
    return result
