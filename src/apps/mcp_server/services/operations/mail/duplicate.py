"""Campaign detail duplication includes reviewed one-address retries and manual drafts."""

from dataclasses import asdict

from apps.mail.services.campaign.content.copy_review import AUDIENCE_CHOICES, copy_as_draft, retry_review
from apps.mail.services.campaign.content.retry_delivery import retry_delivery_snapshot

from ...tools.core import ToolError
from ...tools.core.admin_request import require_permission
from ..framework.registry import PK, TEXT, Plan, register_operation


@register_operation(
    "campaign.duplicate",
    "Copy a campaign as a draft, or prepare an eligible one-address retry. Does not send.",
    "mail.EmailCampaign",
    fields={"pk": PK, "audience": {"enum": list(AUDIENCE_CHOICES)}, "name": TEXT, "retry_address": TEXT},
    optional=("name", "retry_address"),
    routes=("mail_emailcampaign_duplicate_campaign_action",),
)
def duplicate(inv):
    require_permission(inv.ma, inv.request, "add")
    source = inv.obj
    if source.retry_source_campaign_id:
        raise ToolError("A one-address retry draft cannot be duplicated.")
    audience = inv.params["audience"]
    address = inv.params.get("retry_address", "")
    name = inv.params.get("name", "")
    if bool(address) != (audience == "retry"):
        raise ToolError("Specify retry_address only for a one-address retry.")
    review = {"source": source.name, "audience": audience, "send": False}
    delivery_snapshot = ""
    if address:
        eligibility, existing, delivery = retry_review(source, address)
        if not eligibility:
            raise ToolError("This address is no longer eligible for a retry. Return to Bounced addresses.")
        if delivery["route_problem"]:
            raise ToolError(delivery["route_problem"])
        delivery_snapshot = delivery.pop("retry_delivery_snapshot")
        review.update(delivery, retry_address=eligibility.address)
        if existing:
            require_permission(inv.ma, inv.request, "view", existing)
            inv.ctx.bind_rows([existing], eligibility=asdict(eligibility))
            review["existing_retry"] = str(existing.pk)
        else:
            snapshot = retry_delivery_snapshot(
                rejected_sender_provider=eligibility.rejected_sender_provider, expected_token=delivery_snapshot
            )
            inv.ctx.bind_rows([snapshot.pop("retry_email_config")], snapshot=snapshot, eligibility=asdict(eligibility))
    # The framework already includes the campaign's selected and excluded members in its reviewed state.

    def commit():
        draft, created = copy_as_draft(
            source, audience=audience, address=address, name=name, expected_delivery_snapshot=delivery_snapshot
        )
        if created:
            inv.ma.log_addition(inv.request, draft, "Duplicated campaign through MCP.")
        return {"pk": str(draft.pk), "created": created, "name": draft.name}

    return Plan(review, commit)
