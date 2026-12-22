"""Individual and bulk actions on reviewed bounced addresses."""

from django.shortcuts import get_object_or_404

from apps.mail.admin.email_monitoring import address_actions as actions
from apps.mail.admin.email_monitoring.address_confirm import Action, confirmation_text, deletion_summary
from apps.mail.models import BouncedAddress
from apps.mail.services.email_monitoring.addresses.actions import replace
from apps.mail.services.email_monitoring.addresses.actions.targets import member_admin

from ...tools.admin.related.selection import deletion
from ...tools.core import ToolError
from ..framework.registry import FLAG, PK, PKS, TEXT, Plan, register_operation
from .rates import MAIL

BASE = "mail_email_monitoring_addresses"
DETAIL = "mail_email_monitoring_address"
NOTE = {"type": "string", "maxLength": 500}
VALUES = {
    "note": NOTE,
    "new_primary": PK,
    "new_address": TEXT,
    "new_role": {"enum": list(replace.NEW_ROLES)},
    "attest_verified": FLAG,
    "subscribe": FLAG,
    "old_address": {"enum": list(replace.OLD_DISPOSITIONS)},
}


@register_operation(
    "monitor.address_action",
    "Review, suppress or correct a bounced address or manage its linked account.",
    MAIL,
    permission="view",
    fields={"address_id": PK, "action": {"enum": list(actions.SPECS)}, **VALUES},
    optional=tuple(VALUES),
    routes=(DETAIL + "_action",),
)
def single(inv):
    actions.require_mail_access(inv.request)
    action = inv.params["action"]
    row = get_object_or_404(BouncedAddress.objects.select_for_update(), pk=inv.params["address_id"])
    target = actions.load_target(row, lock=True)
    verdict = actions.availability(action, inv.request, target)
    if not verdict.allowed:
        raise ToolError(verdict.reason)
    seen = actions.fingerprint(target)
    values = {k: v for k, v in inv.params.items() if k in VALUES}
    preview = {
        "address": row.address,
        "effect": actions.SPECS[action].effect,
        "typed": confirmation_text(action, target),
    }
    if action == Action.REPLACE:
        if values.get("old_address") == "delete":
            preview["typed"] = target.contact.email_address
        if values.get("attest_verified"):
            preview["attest_address"] = values.get("new_address")
    if action == Action.DELETE_ACCOUNT:
        rows, _ = deletion(member_admin(), inv.request, [target.member])
        inv.ctx.bind_rows(rows)
        preview["cascades"] = deletion_summary(inv.request, target.member)["model_count"]
    inv.ctx.bind_state([seen, preview])

    def commit():
        # A signed-in Admin typed this at decision time. No confirmation is accepted in client arguments.
        reviewed = inv.ctx.approved_preview
        values["confirm"] = reviewed["typed"]
        values["attest_verified"] = bool(reviewed.get("attest_address"))
        try:
            message = actions.apply_action(inv.request, row.pk, action, seen=seen, values=values)
        except (actions.ActionRefused, actions.StaleConfirmation) as exc:
            raise ToolError(str(exc) or "The address changed. Review it again.") from exc
        return {"message": message}

    return Plan(preview, commit)


@register_operation(
    "monitor.address_bulk",
    "Apply an allowed reversible action to selected addresses.",
    MAIL,
    permission="view",
    fields={"action": {"enum": list(actions.QUICK_ACTIONS)}, "ids": PKS, "note": NOTE},
    optional=("note",),
    routes=(BASE + "_bulk",),
)
def bulk(inv):
    actions.require_mail_access(inv.request)
    inv.request.POST.setlist("ids", inv.params["ids"])
    rows = actions._selected(inv.request)
    if len(rows) != len(inv.params["ids"]):
        raise ToolError("Some addresses are missing or too many were selected.")
    action = inv.params["action"]
    entries = actions._bulk_rows(inv.request, action, rows)
    for item in entries:
        inv.request.POST[f"fp_{item['row'].pk}"] = item["fingerprint"]
    inv.ctx.bind_state([item["fingerprint"] for item in entries])

    def commit():
        applied, skipped = actions._bulk_apply(inv.request, action, rows, {"note": inv.params.get("note", "")})
        return {"applied": len(applied), "skipped": [{"pk": str(row.pk), "reason": reason} for row, reason in skipped]}

    return Plan(
        {
            "effect": actions.SPECS[action].effect,
            "selection": [{"address": i["row"].address, "blocked_by": i["verdict"].reason} for i in entries],
        },
        commit,
    )
