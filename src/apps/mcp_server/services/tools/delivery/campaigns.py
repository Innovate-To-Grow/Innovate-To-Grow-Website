"""Read campaign progress and enqueue reviewed drafts through the normal per-recipient outbox."""

from functools import partial

from django.core.exceptions import ValidationError

from apps.mail.models import SmsConfig
from apps.mail.services.campaign.content.retry import (
    RetryRefused,
    assert_retry_campaign_eligible,
    assert_retry_recipients,
)
from apps.mail.services.campaign.dispatch.channels import EMAIL, SMS
from apps.mail.services.campaign.dispatch.queueing import queue_email_campaign, queue_sms_campaign
from apps.mail.services.sms.content.compose import refuse_unsendable
from apps.mail.services.sms.policy import quiet_hours
from apps.mail.services.sms.policy.errors import SmsSendRefused

from ..core import FULL, Tool, ToolError, register
from .common import IDENTIFIER, REVISION, check_revision, inputs, revision, target

CHANNELS = {"email": EMAIL, "sms": SMS}


def _revision(ctx, campaign, recipients, channel):
    # Membership, exclusions and suppressions can change without touching the campaign's updated_at.
    audience = sorted((row[channel.recipient_address_key], str(row["member_id"])) for row in recipients)
    return revision(
        ctx,
        {
            "model": campaign._meta.label,
            "draft": {field.attname: field.value_from_object(campaign) for field in campaign._meta.concrete_fields},
            "audience": audience,
        },
    )


def campaign_status(ctx, arguments):
    name = arguments.get("channel")
    if not isinstance(name, str) or name not in CHANNELS:
        raise ToolError("Choose email or sms.")
    channel = CHANNELS[name]
    campaign, _, _ = target(ctx, arguments, channel.campaign_model, "campaign_id", extra=("channel",))
    result = {
        "campaign_id": str(campaign.pk),
        "channel": name,
        "status": campaign.status,
        "total": campaign.total_recipients,
        "sent": campaign.sent_count,
        "failed": campaign.failed_count,
    }
    if campaign.status != "draft":
        return result

    recipients = channel.recipients(campaign)
    result.update(total=len(recipients), skipped=len(recipients.skipped), audience=campaign.get_audience_type_display())
    if channel is SMS:
        # Reading status must not create the deployment's SMS settings singleton.
        config = SmsConfig.objects.first() or SmsConfig()
        result["held_until"] = quiet_hours.held_until(config=config)
    try:
        if channel is SMS:
            refuse_unsendable(campaign, config=config)
        else:
            eligibility = assert_retry_campaign_eligible(campaign)
            assert_retry_recipients(campaign, recipients, eligibility=eligibility)
    except (RetryRefused, SmsSendRefused):
        result["blocked"] = "Review the campaign's retry or SMS link settings in Admin."
        return result
    if not recipients:
        result["blocked"] = "No eligible recipients."
        return result
    result["send_arguments"] = {
        "campaign_id": str(campaign.pk),
        "recipient_count": len(recipients),
        "revision": _revision(ctx, campaign, recipients, channel),
    }
    return result


def send_campaign(ctx, arguments, *, channel):
    campaign, model_admin, request = target(
        ctx, arguments, channel.campaign_model, "campaign_id", write=True, extra=("recipient_count", "revision")
    )
    if campaign.status != "draft":
        raise ToolError("Only drafts can be sent. Check get_campaign_status for progress.")

    def validate(locked, recipients):
        count = arguments["recipient_count"]
        if type(count) is not int or count <= 0 or count != len(recipients):
            raise ToolError("The recipient count must match the non-empty audience in get_campaign_status.")
        check_revision(arguments["revision"], _revision(ctx, locked, recipients, channel), "get_campaign_status")

    try:
        campaign.full_clean()
        if channel is SMS:
            refuse_unsendable(campaign)
            queue = queue_sms_campaign
        else:
            queue = queue_email_campaign
        counts = queue(campaign, sent_by=ctx.user, validate_recipients=validate)
    except (ValidationError, ValueError, SmsSendRefused) as exc:
        raise ToolError("The campaign cannot be queued. Review the draft and delivery settings in Admin.") from exc

    note = f"Queued {counts['total']} deliveries for {campaign._meta.label} {campaign.pk}. Delivery cannot be undone."
    model_admin.log_change(request, campaign, note)
    ctx.note_side_effect(note)
    return {"campaign_id": str(campaign.pk), "status": "queued", "total": counts["total"]}


register(
    Tool(
        name="get_campaign_status",
        title="Check an email or SMS campaign",
        description="Get aggregate delivery progress or a draft's eligible audience size and send arguments. "
        "Identify the draft with get_record before requesting approval. No messages are sent.",
        handler=campaign_status,
        input_schema=inputs(channel={"type": "string", "enum": list(CHANNELS)}, campaign_id=IDENTIFIER),
    ),
    *(
        Tool(
            name=f"send_{name}_campaign",
            title=f"Send an {name.upper()} campaign",
            description=f"Queue a saved {name} draft for delivery. Show the intended campaign and recipient count. "
            "Use send_arguments from get_campaign_status and request client approval. Delivery cannot be undone.",
            access=FULL,
            requires_delivery=True,
            side_effects="Queues campaign messages for external delivery.",
            handler=partial(send_campaign, channel=channel),
            input_schema=inputs(
                campaign_id=IDENTIFIER, recipient_count={"type": "integer", "minimum": 1}, revision=REVISION
            ),
        )
        for name, channel in CHANNELS.items()
    ),
)
