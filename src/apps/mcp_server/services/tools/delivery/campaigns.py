"""Read campaign progress and enqueue reviewed drafts through the normal per-recipient outbox (``campaign_read``
finds the campaign, versions the draft and counts progress)."""

from functools import partial

from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils.html import strip_tags
from django.utils.text import Truncator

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

from ...limits.recipients import max_campaign_recipients, send_refusal
from ..core import APPROVAL_NOTE, FULL, Tool, ToolError, register
from .campaign_read import campaign_revision, delivery_counts, find_campaign
from .common import (
    CAMPAIGN_JOBS_OFF,
    IDENTIFIER,
    REVISION,
    check_fields,
    check_revision,
    inputs,
    jobs_off,
    require_change,
    require_jobs,
)

CHANNELS = {"email": EMAIL, "sms": SMS}
SEND_FIELDS = {"campaign_id", "recipient_count", "revision"}


def campaign_status(ctx, arguments):
    name = arguments.get("channel")
    if not isinstance(name, str) or name not in CHANNELS:
        raise ToolError("Choose email or sms.")
    channel = CHANNELS[name]
    campaign, _, _ = find_campaign(ctx, arguments, channel, extra=("channel",))
    result = {
        "campaign_id": str(campaign.pk),
        # The admin label only: subjects and message text stay out of status results.
        "name": campaign.name or "Untitled campaign",
        "channel": name,
        "status": campaign.status,
        "total": campaign.total_recipients,
        "sent": campaign.sent_count,
        "failed": campaign.failed_count,
    }
    if campaign.status != "draft":
        return {**result, **delivery_counts(channel, campaign)}

    recipients = channel.recipients(campaign)
    result.update(total=len(recipients), skipped=len(recipients.skipped), audience=campaign.get_audience_type_display())
    result["recipient_limit"] = max_campaign_recipients()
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
    except RetryRefused as exc:
        # The policy's own reason (no addresses in it), so the user knows what to fix.
        result["blocked"] = (
            f"This retry campaign cannot be sent: {exc.reason.value} Review its retry settings in I2G Admin."
        )
        return result
    except SmsSendRefused as exc:
        result["blocked"] = f"This SMS campaign cannot be sent: {exc} Review the campaign in I2G Admin."
        return result
    if not recipients:
        result["blocked"] = "No eligible recipients."
        return result
    if blocked := jobs_off(CAMPAIGN_JOBS_OFF) or send_refusal(len(recipients)):
        return {**result, "blocked": blocked}
    result["send_arguments"] = {
        "campaign_id": str(campaign.pk),
        "recipient_count": len(recipients),
        "revision": campaign_revision(ctx, campaign, recipients, channel),
    }
    return result


def preview_send(ctx, arguments, *, channel):
    """The approval preview: what will be sent and to how many, checked against the current state. The Admin who
    approves sees the content, so a draft rewritten just before the request cannot pass as the one they know."""
    check_fields(arguments, SEND_FIELDS)
    require_jobs(CAMPAIGN_JOBS_OFF)
    name = next(key for key, value in CHANNELS.items() if value is channel)
    status = campaign_status(ctx, {"channel": name, "campaign_id": arguments["campaign_id"]})
    if status["status"] != "draft":
        raise ToolError("Only drafts can be sent. Check get_campaign_status for progress.")
    expected = status.get("send_arguments")
    if expected is None:
        raise ToolError(status.get("blocked") or "This draft cannot be sent now.")
    count = arguments["recipient_count"]
    if type(count) is not int or count != expected["recipient_count"]:
        raise ToolError("The recipient count must match the non-empty audience in get_campaign_status.")
    check_revision(arguments["revision"], expected["revision"], "get_campaign_status")
    model = channel.campaign_model
    require_change(ctx, model, status["campaign_id"])
    campaign = model.objects.get(pk=status["campaign_id"])
    content = campaign.message if channel is SMS else f"{campaign.subject}\n{strip_tags(campaign.body)}"
    preview = {
        "action": f"Send this {name} campaign to {expected['recipient_count']} recipients. Delivery cannot be undone.",
        "campaign_id": status["campaign_id"],
        "name": status["name"],
        "channel": name,
        "audience": status["audience"],
        "recipient_count": expected["recipient_count"],
        "skipped": status["skipped"],
        "content": Truncator(content.strip()).chars(400),
        "last_changed": str(campaign.updated_at),
        "review_in_admin": reverse(
            f"admin:{model._meta.app_label}_{model._meta.model_name}_change", args=[campaign.pk]
        ),
    }
    if "held_until" in status:
        preview["held_until"] = status["held_until"]
    return preview


def send_campaign(ctx, arguments, *, channel):
    campaign, model_admin, request = find_campaign(
        ctx, arguments, channel, write=True, extra=("recipient_count", "revision")
    )
    if campaign.status != "draft":
        raise ToolError("Only drafts can be sent. Check get_campaign_status for progress.")

    def validate(locked, recipients):
        if reason := send_refusal(len(recipients)):
            raise ToolError(reason)
        count = arguments["recipient_count"]
        if type(count) is not int or count <= 0 or count != len(recipients):
            raise ToolError("The recipient count must match the non-empty audience in get_campaign_status.")
        check_revision(
            arguments["revision"], campaign_revision(ctx, locked, recipients, channel), "get_campaign_status"
        )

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
        "Progress counts uncertain deliveries (they may have reached the person) apart from failed ones. A draft's "
        "recipient_limit is the most recipients one send may queue; a larger audience is blocked here: send it in I2G "
        "Admin. Identify the draft with get_record before requesting approval. No messages are sent.",
        handler=campaign_status,
        input_schema=inputs(channel={"type": "string", "enum": list(CHANNELS)}, campaign_id=IDENTIFIER),
    ),
    *(
        Tool(
            name=f"send_{name}_campaign",
            title="Send an SMS campaign" if name == "sms" else "Send an email campaign",
            description=f"Queue a saved {name} draft for delivery. Call with send_arguments from "
            "get_campaign_status; an audience over its recipient_limit is refused. Delivery cannot be undone."
            + APPROVAL_NOTE,
            approval_reason=f"Queues {name} messages to every recipient in the preview; delivery cannot be undone.",
            access=FULL,
            requires_delivery=True,
            side_effects="Queues campaign messages for external delivery.",
            preview=partial(preview_send, channel=channel),
            handler=partial(send_campaign, channel=channel),
            input_schema=inputs(
                campaign_id=IDENTIFIER, recipient_count={"type": "integer", "minimum": 1}, revision=REVISION
            ),
        )
        for name, channel in CHANNELS.items()
    ),
)
