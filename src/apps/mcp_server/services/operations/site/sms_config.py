"""Approve and replay SMS settings changes with the Admin form's sign-in link safeguards."""

from apps.mail.models import SmsLinkToken

from ...tools.core import ToolError
from ..adapters.forms import form_plan
from ..framework.registry import PK, VALUES, Plan, register_operation


@register_operation(
    "mail.SmsConfig.change",
    "Change mail.SmsConfig through its admin form.",
    "mail.SmsConfig",
    fields={"pk": PK, "values": VALUES},
)
def change(inv):
    previous = inv.obj.personal_link_state

    def review(updated):
        if previous.on and updated.personal_sign_in_on:
            inv.ctx.bind_state([])
            return {}
        # The settings row is already locked by the write adapter. Keep existing live links locked and
        # bind the exact affected IDs without exposing any member, destination, or token data.
        affected = SmsLinkToken.objects.outstanding_personal().filter(epoch=previous.epoch)
        ids = list(affected.select_for_update().order_by("pk").values_list("pk", flat=True))
        inv.ctx.bind_state(ids)
        if previous.on or ids:
            return {"personal_links_to_revoke": len(ids)}
        return {}

    plan = form_plan(inv, inv.params["values"], review=review)

    def commit():
        result = plan.commit()
        revocation = inv.obj.revocation
        revoked = revocation.revoked_count if revocation else 0
        if revoked != plan.preview.get("personal_links_to_revoke", 0):
            raise ToolError("The personal link set changed. Request a fresh preview and approval in I2G Admin.")
        return {**result, "revoked_personal_links": revoked}

    return Plan(plan.preview, commit)
