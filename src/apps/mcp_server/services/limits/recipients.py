"""The most recipients one call over MCP may queue for delivery: the volume cap the review asked for (B-S1).

It holds a campaign send (``send_email_campaign``, ``send_sms_campaign``) and the *Resume paused recipients* action
of ``run_admin_action``, which queues again the recipients the delivery limits held back. ``send_ticket_emails`` keeps
its own bound (``inline_batch_limit``). A call over the limit is refused before an Admin is asked to approve
it, and again when the approved call queues, against the audience as it is then. Nothing is cut to fit, so no send
reaches a part of an audience that no Admin saw: a larger one is sent in I2G Admin, whose send asks for the campaign's
name (or, when a person wants it, as several sends, each approved).

The limit is ``settings.MCP_MAX_CAMPAIGN_RECIPIENTS`` (a whole number above 0; anything else is ignored) and 500 when
unset: the figure the delivery-rate seeds already use for Microsoft Graph's recipients per message and external
recipients per hour. It is a ceiling per call, not a rate: the delivery-rate limiter still paces what is queued.
"""

from django.conf import settings

from apps.mail.services.campaign.dispatch.channels import EMAIL, PAUSED_STATUS, SMS
from apps.mail.services.campaign.dispatch.resume import BUSY_STATUSES

DEFAULT_MAX_CAMPAIGN_RECIPIENTS = 500
RESUME_ACTION = "resume_paused_recipients_action"
# The admin actions that queue a campaign's paused recipients again, and the channel each one delivers on.
RESUMING_ACTIONS = {(channel.campaign_model._meta.label_lower, RESUME_ACTION): channel for channel in (EMAIL, SMS)}


def max_campaign_recipients() -> int:
    """The most recipients one call may queue: ``MCP_MAX_CAMPAIGN_RECIPIENTS`` when it is a whole number above 0."""
    try:
        configured = int(getattr(settings, "MCP_MAX_CAMPAIGN_RECIPIENTS", None) or 0)
    except (TypeError, ValueError):
        configured = 0
    return configured if configured > 0 else DEFAULT_MAX_CAMPAIGN_RECIPIENTS


def send_refusal(count: int) -> str | None:
    """Why a campaign send to ``count`` eligible recipients is refused, or None when it fits the limit."""
    limit = max_campaign_recipients()
    if count <= limit:
        return None
    return (
        f"This audience has {count:,} eligible recipients, more than one send over MCP may queue ({limit:,}). "
        "Send the campaign in I2G Admin, or narrow its audience and check the status again."
    )


def paused_to_resume(model, action: str, pks) -> int | None:
    """How many paused recipients ``action`` would queue again on the campaigns ``pks``; None when ``action`` is not
    one that resumes them. A campaign still sending is left alone by the action, so its paused recipients do not count.
    """
    channel = RESUMING_ACTIONS.get((model._meta.label_lower, action))
    if channel is None:
        return None
    paused = channel.log_model.objects.filter(campaign_id__in=list(pks), status=PAUSED_STATUS)
    return paused.exclude(campaign__status__in=BUSY_STATUSES).count()


def resume_refusal(model, action: str, pks) -> str | None:
    """Why resuming the paused recipients of the campaigns ``pks`` is refused, or None (another action, or it fits)."""
    count, limit = paused_to_resume(model, action, pks), max_campaign_recipients()
    if count is None or count <= limit:
        return None
    return (
        f"Resuming would queue {count:,} paused recipients, more than one call over MCP may queue ({limit:,}). "
        "Resume them in I2G Admin, or run the action on fewer campaigns."
    )


def resume_preview(model, action: str, pks) -> dict:
    """What an approval preview adds for a resume: how many recipients it queues again, and the limit."""
    count = paused_to_resume(model, action, pks)
    return {} if count is None else {"paused_recipients": count, "recipient_limit": max_campaign_recipients()}
