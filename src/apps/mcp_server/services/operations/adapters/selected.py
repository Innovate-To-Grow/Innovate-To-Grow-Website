"""Explicit non-generic changelist workflows. No arbitrary action or POST input."""

from functools import partial

from ...tools.admin.catalog.admin_parts import action_description
from ...tools.admin.related.selection import action_messages, deletion, selected_rows
from ...tools.admin.writes.action_response import interpret
from ...tools.core import PermissionDeniedError, ToolError
from ..framework.registry import PKS, Plan, register_operation

SELECTIONS = {
    "authn.RSAKeypair": "delete_selected deactivate_keypairs regenerate_keys",
    "authn.AdminInvitation": "delete_selected resend_invitations cancel_invitations",
    "authn.ContactEmail": "delete_selected make_primary mark_verified mark_unverified toggle_subscribe",
    "authn.ContactPhone": "delete_selected mark_unverified",
    "authn.MemberSheetSyncConfig": "delete_selected",
    "core.SendVerificationConfig": "delete_selected",
    "system_intelligence.LLMProviderConfig": "delete_selected",
    "token_blacklist.BlacklistedToken": "delete_selected",
    "cms.CMSPage": "duplicate_pages delete_selected",
    "cms.RouteRedirect": "retry_edge_sync",
    "dynamic_forms.DynamicFormResponse": "mark_reviewed mark_unreviewed",
    "helpdesk.IngestRecord": "retry dismiss",
    "helpdesk.ResponseTemplate": "delete_selected",
    "helpdesk.TicketCategory": "delete_selected",
    "helpdesk.Ticket": "delete_selected close_tickets reopen_tickets mark_read mark_unread move_to_queue merge_tickets mark_spam",
    "mail.LoginLinkToken": "revoke_selected_action",
    "mail.SmsLinkToken": "revoke_selected_action",
    "mail.SmsOptOut": "lift_staff_opt_outs",
}


def selection(action, inv):
    ma, request = inv.ma, inv.request
    request.POST["action"] = action
    request.POST["post"] = "yes"
    request.POST.setlist("_selected_action", inv.params["pks"])
    entry = ma.get_actions(request).get(action)
    if not entry:
        raise PermissionDeniedError("This admin action is not available to you.")
    func, _, title = entry
    permission = OPERATIONS_PERMISSIONS.get(action, "change")
    pks, queryset = selected_rows(ma, request, inv.params["pks"], permission=permission)
    rows, counts = list(queryset), {}
    if action == "delete_selected":
        rows, counts = deletion(ma, request, rows)
    elif action == "make_primary":
        rows = [*rows, *ma.model.objects.filter(member_id__in=[obj.member_id for obj in rows])]
    elif action == "duplicate_pages":
        rows = [*rows, *(block for page in rows for block in page.blocks.all())]
    inv.ctx.bind_rows(rows)
    preview = {"action": action_description(ma.model, title), "pks": pks, "cascades": counts}

    if action in {"merge_tickets", "mark_spam"}:
        chosen = list(queryset.order_by("number"))
        refusal = ma.selection_refusal(action, chosen)
        if refusal:
            raise ToolError(refusal)
        preview["confirmation_note"] = ma._confirmation_note(action, chosen)
        inv.ctx.bind_state(preview["confirmation_note"])

    def commit():
        from ...tools.admin.writes.action_response import created_rows

        with created_rows() as created:
            interpret(func(ma, request, queryset))
        return {
            "selected": len(pks),
            "created": [str(obj.pk) for obj in created if type(obj) is ma.model],
            **action_messages(request, action),
        }

    return Plan(preview, commit)


OPERATIONS_PERMISSIONS = {
    "delete_selected": "delete",
    "duplicate_pages": "add",
    "revoke_selected_action": "view",
    "retry": "view",
    "dismiss": "view",
    "lift_staff_opt_outs": "view",
}
OPT_INS = {"resend_invitations": ("allow_delivery",), "retry": ("allow_delivery",)}
for label, names in SELECTIONS.items():
    for name in names.split():
        register_operation(
            f"{label}.{name}",
            f"{name.replace('_', ' ').capitalize()} on {label}.",
            label,
            permission=OPERATIONS_PERMISSIONS.get(name, "change"),
            fields={"pks": PKS},
            actions=(name,),
            opt_ins=OPT_INS.get(name, ()),
        )(partial(selection, name))
