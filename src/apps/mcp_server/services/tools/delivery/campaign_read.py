"""Reading a campaign for the campaign tools: finding it on its channel, the revision that binds a send to the draft
and its audience, and a sent campaign's progress counted from its recipient logs.

The campaign's own totals (``aggregate_campaign``) count an ``uncertain`` delivery as failed. Its provider call ended
without a clear answer, so it may have reached the person, and resending it as a failure could reach them twice: the
progress reports it apart, with a note. A skipped recipient (an SMS opt-out) was never sent anything, on purpose.
"""

from django.db.models import Count
from django.utils.html import strip_tags
from django.utils.text import Truncator

from apps.mail.services.campaign.content.preview import split_html_marker
from apps.mail.services.campaign.dispatch.channels import SMS

from .common import CAMPAIGN_JOBS_OFF, revision, target

UNCERTAIN = "uncertain"
WRONG_CHANNEL = (
    "Record not found or unavailable. Check the channel: an email campaign's id works only with channel email "
    "(send_email_campaign), an SMS campaign's only with channel sms (send_sms_campaign)."
)
UNCERTAIN_NOTE = (
    "uncertain: the provider call ended without a clear answer, so these may have reached the person. Review them in "
    "I2G Admin before any resend; do not resend them as failures."
)


def find_campaign(ctx, arguments, channel, **options):
    """``target`` for the ``campaign_id`` argument on ``channel``: a not-found answer says to check the channel."""
    return target(
        ctx,
        arguments,
        channel.campaign_model,
        "campaign_id",
        not_found=WRONG_CHANNEL,
        jobs_off=CAMPAIGN_JOBS_OFF,
        **options,
    )


def campaign_revision(ctx, campaign, recipients, channel):
    # Membership, exclusions and suppressions can change without touching the campaign's updated_at.
    def destinations(rows):
        return sorted((row[channel.recipient_address_key], str(row["member_id"])) for row in rows)

    return revision(
        ctx,
        {
            "model": campaign._meta.label,
            "draft": {field.attname: field.value_from_object(campaign) for field in campaign._meta.concrete_fields},
            "audience": destinations(recipients),
            "skipped": destinations(recipients.skipped),
        },
    )


def review_message(ctx, channel, campaign):
    """Keep the requested draft for Admin review. Only the bounded excerpt goes to the AI client."""
    if channel is SMS:
        excerpt = campaign.message
        ctx.admin_review["message"] = excerpt
    else:
        is_html, body = split_html_marker(campaign.body)
        ctx.admin_review["subject"] = campaign.subject
        ctx.admin_review["body_html" if is_html else "message"] = body
        excerpt = f"{campaign.subject}\n{strip_tags(campaign.body)}"
    text = excerpt.strip()
    return {"content": Truncator(text).chars(400), **({"content_truncated": True} if len(text) > 400 else {})}


def delivery_counts(channel, campaign) -> dict:
    """A queued or sent campaign's progress from its recipient logs; {} when it has none (the campaign's own totals
    stand)."""
    rows = channel.log_model.objects.filter(campaign_id=campaign.pk).values("status").annotate(count=Count("id"))
    statuses = {row["status"]: row["count"] for row in rows}
    if not statuses:
        return {}
    uncertain = statuses.get(UNCERTAIN, 0)
    counts = {
        "total": sum(statuses.values()),
        "sent": sum(statuses.get(status, 0) for status in channel.success_statuses),
        "failed": sum(statuses.get(status, 0) for status in channel.failed_statuses if status != UNCERTAIN),
        UNCERTAIN: uncertain,
        "skipped": sum(statuses.get(status, 0) for status in channel.skipped_statuses),
    }
    if uncertain:
        counts["note"] = UNCERTAIN_NOTE
    return counts
