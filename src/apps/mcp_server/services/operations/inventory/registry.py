"""Enumerate capabilities independently of the MCP exposure filter. Never call a view or invoke an action."""

from copy import copy
from dataclasses import dataclass
from types import SimpleNamespace

from django.contrib import admin
from django.contrib.auth import get_user_model

from apps.core.services.background_jobs.registry import registered_job_kinds
from apps.mcp_server.models import McpConnection

from ...tools.admin.bridge.exposure import (
    DELIVERY_ACTIONS,
    PRIVATE_LOGS,
    REVIEWED_ACTIONS,
    is_exposed,
    is_exposed_target,
)
from ...tools.admin.related.formsets import inline_permissions
from ...tools.core.admin_request import build_admin_request
from ..framework.registry import OPERATIONS
from ..protected import jobs
from .policies import ACTIONS, BUTTONS, HUMAN_ACTIONS, HUMAN_MODELS, HUMAN_ROUTES, ROUTES
from .routing import custom_urls, global_urls, history_name

SPECIAL = {
    "cms.CMSPage": {
        "view": "cms_get_page",
        "add": "cms_create_page",
        "change": "cms_update_page",
        "delete": "cms_delete_page",
    },
    "dynamic_forms.DynamicForm": {"delete": "forms.delete"},
    "dynamic_forms.DynamicFormExport": {"delete": "forms.delete_export"},
    "dynamic_forms.DynamicFormResponse": {"delete": "forms.delete_responses"},
    "core.BackgroundJob": {"view": "get_background_job_status"},
    # These change pages expose controls but no editable object fields.
    "mail.SmsOptOut": {"change": "mail.SmsOptOut.lift_staff_opt_outs"},
    "authn.AdminInvitation": {"change": "authn.AdminInvitation.cancel_invitations"},
    "system_intelligence.SystemIntelligenceConfig": {"delete": "intelligence.delete"},
}
CONDITIONAL_ADDS = {
    "helpdesk.SLATarget",
    "core.SiteMaintenanceControl",
    "cms.SiteSettings",
    "helpdesk.HelpdeskSettings",
}
GENERIC = {"view": "get_record", "add": "create_record", "change": "update_record", "delete": "delete_record"}


@dataclass(frozen=True, order=True)
class Entry:
    kind: str
    model: str
    name: str
    path: str


def sample_request():
    user = get_user_model()(is_active=True, is_staff=True, is_superuser=True)
    grant = McpConnection(owner=user, access_level="full", allow_delivery=True, allow_sheet_sync=True)
    return build_admin_request(SimpleNamespace(user=user, client_ip=None, connection=grant), method="GET")


def human(name):
    return f"Admin/{name}" if name else ""


def model_path(model, verb):
    label = model._meta.label
    if label in PRIVATE_LOGS and verb == "view":
        return "Admin/assistant-logs"
    if path := SPECIAL.get(label, {}).get(verb):
        return path
    if is_exposed(model, write=verb != "view"):
        return GENERIC[verb]
    name = label + (".records" if verb == "view" else "." + verb)
    if name in OPERATIONS:
        return name
    if verb == "delete" and label + ".delete_selected" in OPERATIONS:
        return label + ".delete_selected"
    from ..site.configuration import INSTALL_IN_ADMIN

    return human(HUMAN_MODELS.get(label)) if verb == "add" and label in INSTALL_IN_ADMIN else ""


def action_path(model, name):
    label = model._meta.label
    if label in PRIVATE_LOGS and name == "export_data":
        return "Admin/assistant-logs"
    for op in OPERATIONS.values():
        if op.model == label and name in op.actions:
            return op.name
    if is_exposed(model, write=True) and (
        name == "delete_selected" or (label.lower(), name) in DELIVERY_ACTIONS | REVIEWED_ACTIONS
    ):
        return "run_admin_action"
    return ACTIONS.get((label, name)) or human(HUMAN_ACTIONS.get((label, name)))


def route_path(name):
    names = sorted(op.name for op in OPERATIONS.values() if name in op.routes)
    return ", ".join(names) or ROUTES.get(name) or human(HUMAN_ROUTES.get(name))


def inline_entries(model, ma, request):
    from ..adapters.members import CONTACTS
    from .controls import inline_controls

    label = model._meta.label
    for inline in ma.get_inline_instances(request):
        cls = inline.get_formset(request)
        allowed = inline_permissions(inline, cls, request, None)
        perms = ["view", *(name for name, enabled in allowed.items() if enabled)]
        path = ""
        if is_exposed(model) and is_exposed_target(inline.model):
            path = "update_record" if set(perms) - {"view"} else "get_record"
        change = OPERATIONS.get(label + ".change")
        if change and "inlines" in change.schema["properties"]:
            path = change.name
        if label == "authn.Member" and inline.model._meta.label in CONTACTS:
            path = "member.contacts, member.add_with_contacts"
        if label in PRIVATE_LOGS and inline.model._meta.label in PRIVATE_LOGS:
            path = "Admin/assistant-logs"
        if label == "authn.MemberImportBatch":
            path = "members.review"
        yield Entry("inline", label, inline.model._meta.label + " (" + ", ".join(perms) + ")", path)
        if allowed["add"] or allowed["change"]:
            yield from inline_controls(label, inline, cls, path)


def model_entries(model, ma, request):
    from .controls import controls

    label = model._meta.label

    if history := history_name(model, ma):
        yield Entry(
            "history", label, history, "Admin/assistant-logs" if label in PRIVATE_LOGS else "get_record_history"
        )
    post = copy(request)
    post.method = "POST"
    for verb in GENERIC:
        granted = getattr(ma, f"has_{verb}_permission")(request if verb == "view" else post)
        if granted or verb in SPECIAL.get(label, {}) or verb == "add" and label in CONDITIONAL_ADDS:
            path = model_path(model, verb)
            yield Entry("model", label, verb, path)
            if verb in {"add", "change"}:
                yield from controls(ma, request, verb, path)


def entries_for(model, ma, request):
    from .controls import list_controls, sidebar

    label = model._meta.label
    yield from model_entries(model, ma, request)
    yield from sidebar(ma, request)
    yield from list_controls(ma, request)
    yield from inline_entries(model, ma, request)
    if ma.list_editable:
        yield Entry("list edit", label, ", ".join(ma.list_editable), label + ".list_edit")
    names = set(ma.get_actions(request)) | {n for _, n, _ in ma._get_base_actions() if n != "delete_selected"}
    for name in names:
        yield Entry("action", label, name, action_path(model, name))
    for name in set(custom_urls(model, ma)):
        yield Entry("page", label, name, route_path(name))
    for name in getattr(ma, "actions_submit_line", ()):
        yield Entry("button", label, name, BUTTONS.get((label, name), ""))
    for group in ("actions_list", "actions_row", "actions_detail"):
        for name in getattr(ma, group, ()):
            url = f"{model._meta.app_label}_{model._meta.model_name}_{name}"
            yield Entry(group, label, name, route_path(url))


def inventory():
    from .templates import editor_controls, template_controls

    request = sample_request()
    rows = [entry for m, ma in admin.site._registry.items() for entry in entries_for(m, ma, request)]
    rows.extend(template_controls())
    rows.extend(editor_controls())
    rows.extend(Entry("page", "AdminSite", name, route_path(name)) for name in set(global_urls()))
    rows.extend(
        Entry("button", label, name, path)
        for (label, name), path in BUTTONS.items()
        if (label, name) in {("event.Event", "copy_from"), ("event.EventRegistration", "_send_ticket_email")}
    )
    for kind in registered_job_kinds():
        if kind == "event.ticket_email":
            path = "send_ticket_emails, Admin/uncertain-ticket"
        elif kind == "dynamic_forms.export_responses":
            path = "forms.retry_export"
        elif kind in jobs.KINDS:
            path = "retry_background_job, jobs.retry"
        else:
            path = "jobs.retry" if kind in jobs.DELIVERY | jobs.OTHER else ""
        rows.append(Entry("job retry", "core.BackgroundJob", kind, path))
    return sorted(set(rows))
