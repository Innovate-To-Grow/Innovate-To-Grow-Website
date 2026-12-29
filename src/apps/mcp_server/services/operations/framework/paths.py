"""Resolve static matrix paths using this request's connection, action menu and permission hooks."""

from django.contrib import admin
from django.urls import reverse

from ...oauth.urls import issuer
from ...tools.admin.bridge.exposure import split_actions
from ...tools.admin.catalog.admin_parts import action_description
from ...tools.admin.writes.actions import needs_approval
from ...tools.core import FULL, WRITE, PermissionDeniedError, get_tool
from ...tools.core.admin_request import build_admin_request, require_permission
from ..inventory.policies import HANDOFFS, HUMAN_MODELS
from ..inventory.registry import action_path, model_path
from ..inventory.routing import custom_urls, global_urls, history_name
from .handoff import continuations, view_on_site_step
from .registry import OPERATIONS


def direct(tool, ctx):
    return {
        "tool": tool.name,
        "access": tool.access,
        "available": tool.available_to(ctx.connection),
        "requires_approval": tool.needs_approval,
        "conditional_approval": tool.access == WRITE and not tool.needs_approval,
        "opt_ins": [
            key
            for key, required in [
                ("allow_delivery", tool.requires_delivery),
                ("allow_sheet_sync", tool.requires_sheet_sync),
            ]
            if required
        ],
    }


def adapter(op, ctx):
    return {
        "operation": op.name,
        "model": op.model,
        "title": op.title,
        "tool": "execute_admin_operation" if op.access == FULL else "preview_admin_operation",
        "access": op.access,
        "opt_ins": list(op.opt_ins),
        "available": op.allowed(ctx.connection),
        "requires_approval": op.access == FULL,
        "finish_in_admin": op.finish_in_admin,
        **({"conditional_finish_in_admin": True} if op.conditional_finish_in_admin else {}),
    }


def resolution(ctx, path):
    if op := OPERATIONS.get(path):
        item = adapter(op, ctx)
        try:
            op.admin(ctx)
        except PermissionDeniedError:
            item["available"] = False
        return item
    if tool := get_tool(path):
        return direct(tool, ctx)
    return {
        "tool": "I2G Admin",
        "available": False,
        "note": HANDOFFS.get(path.removeprefix("Admin/"), "No registered adapter."),
    }


def actions(ctx, model, ma):
    request = build_admin_request(ctx, method="GET")
    require_permission(ma, request, "view")
    offered, withheld = split_actions(ma, request)
    for name, (_, _, description) in ma.get_actions(request).items():
        path = action_path(model, name)
        item = resolution(ctx, path)
        if path == "run_admin_action":
            required = needs_approval(model, name)
            item.update(access=FULL if required else WRITE, requires_approval=required, conditional_approval=False)
            item["available"] &= not required or ctx.connection.allows(FULL)
        if path == "run_admin_action" and name not in offered:
            item.update(available=False, note=withheld[name][1])
        yield {"name": name, "description": action_description(model, description), **item}


def catalog(ctx, label, obj=None, *, app=None, query=None):
    request = build_admin_request(ctx, method="GET")
    if not label:
        return {
            "models": sorted(
                model._meta.label
                for model, ma in admin.site._registry.items()
                if ma.has_view_or_change_permission(request)
            ),
            "navigation": navigation(request, app, query),
            "continuations": list(continuations(global_urls())),
        }
    model, ma = registered(label)
    require_permission(ma, request, "view")
    opts = model._meta
    paths = {}
    change_request = build_admin_request(ctx, method="POST")
    allowed = {
        "view": ma.has_view_or_change_permission(request, obj),
        "add": ma.has_add_permission(change_request),
        "change": ma.has_change_permission(change_request, obj),
        "delete": ma.has_delete_permission(change_request, obj),
    }
    for verb, permitted in allowed.items():
        if permitted:
            paths[verb] = resolution(ctx, model_path(model, verb))
    if allowed["view"] and history_name(model, ma):
        paths["history"] = resolution(ctx, "get_record_history")
    steps = list(continuations(custom_urls(model, ma), obj))
    if allowed["view"] and (step := view_on_site_step(ma, obj)):
        steps.append(step)
    changelist = issuer() + reverse(f"admin:{opts.app_label}_{opts.model_name}_changelist")
    if label in HUMAN_MODELS:
        steps.append({"page": label, "reason": HANDOFFS[HUMAN_MODELS[label]], "browser_url": changelist})
    if HUMAN_MODELS.get(label) == "credentials" or label == "core.SiteMaintenanceControl":
        for verb, args in (("add", ()), ("change", (obj.pk,) if obj is not None else None)):
            if allowed[verb] and args is not None:
                name = f"{opts.app_label}_{opts.model_name}_{verb}"
                steps.append(
                    {
                        "page": name,
                        "reason": HANDOFFS["credentials"],
                        "browser_url": issuer() + reverse("admin:" + name, args=args),
                    }
                )
    if label == "authn.Member" and allowed["add"]:
        steps.append(
            {
                "page": "authn_member_add",
                "reason": HANDOFFS["identity"],
                "browser_url": issuer() + reverse("admin:authn_member_add"),
            }
        )
    return {
        "model": label,
        "record_tools": paths,
        "permissions": allowed,
        "continuations": steps,
        "admin_url": changelist,
    }


def navigation(request, app=None, query=None):
    """Use the same permitted apps and displayed names as the Admin index and quick search."""
    result = []
    for group in admin.site.get_app_list(request, app_label=app):
        app_matches = not query or query in group["name"].lower()
        entries = [
            {"model": entry["model"]._meta.label, "name": entry["name"], "admin_url": entry.get("admin_url")}
            for entry in group["models"]
            if app_matches or query in entry["name"].lower()
        ]
        if entries:
            result.append({"app": group["app_label"], "name": group["name"], "models": entries})
    return result


def registered(name):
    from ...tools.core import ToolError

    for model, ma in admin.site._registry.items():
        if model._meta.label_lower == name.lower():
            return model, ma
    raise ToolError("Unknown registered model.")
