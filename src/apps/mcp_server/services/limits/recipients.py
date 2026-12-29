"""The MCP volume cap for the action that resumes paused campaign recipients.

Initial sends use the shared campaign outbox for the complete approved audience. The delivery-rate limiter
paces both initial deliveries and resumed deliveries as they run.
"""

from django.conf import settings

from apps.mail.services.campaign.dispatch.channels import EMAIL, PAUSED_STATUS, SMS
from apps.mail.services.campaign.dispatch.resume import BUSY_STATUSES

DEFAULT_MAX_CAMPAIGN_RECIPIENTS = 500
RESUME_ACTION = "resume_paused_recipients_action"
# The admin actions that queue a campaign's paused recipients again, and the channel each one delivers on.
RESUMING_ACTIONS = {(channel.campaign_model._meta.label_lower, RESUME_ACTION): channel for channel in (EMAIL, SMS)}


def max_campaign_recipients() -> int:
    """The most paused recipients one call may resume: ``MCP_MAX_CAMPAIGN_RECIPIENTS`` when it is a whole number above 0."""
    try:
        configured = int(getattr(settings, "MCP_MAX_CAMPAIGN_RECIPIENTS", None) or 0)
    except (TypeError, ValueError):
        configured = 0
    return configured if configured > 0 else DEFAULT_MAX_CAMPAIGN_RECIPIENTS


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
