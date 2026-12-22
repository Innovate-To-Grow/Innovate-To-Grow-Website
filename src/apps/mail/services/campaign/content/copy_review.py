"""Review a draft's audience and apply the selected copy mode, including one-address retries."""

from apps.core.models import EmailServiceConfig
from apps.mail.models import EmailCampaign

from .duplicate import create_retry_campaign, duplicate_campaign
from .retry import RetryRefused, retry_eligibility_for
from .retry_delivery import retry_delivery_snapshot_token
from .retry_route import assert_alternate_retry_route

AUDIENCE_CHOICES = ("same", "manual", "retry")


def copy_as_draft(campaign, *, audience, name="", address="", expected_delivery_snapshot=""):
    """Return the new draft, or the existing retry and a false creation flag."""
    if audience == "retry":
        return create_retry_campaign(
            campaign, address, name=name, expected_delivery_snapshot=expected_delivery_snapshot
        )
    return duplicate_campaign(campaign, name=name, new_manual_audience=audience == "manual"), True


def retry_review(campaign, address):
    """Shared confirmation data. The signed delivery snapshot stays on the trusted side of the interface."""
    eligibility = retry_eligibility_for(campaign, address)
    existing = None
    if eligibility:
        existing = EmailCampaign.objects.filter(
            retry_source_campaign=campaign, retry_address=eligibility.address
        ).first()
    return eligibility, existing, _retry_sending_context(eligibility, existing)


def _retry_sending_context(eligibility, existing_retry) -> dict:
    """Describe the reviewed transport and refuse to offer an unchanged rejected route."""
    retry_config = EmailServiceConfig.load() if eligibility and existing_retry is None else None
    if existing_retry is not None:
        retry_sending_method = dict(EmailServiceConfig.Provider.choices).get(
            existing_retry.retry_sending_provider, existing_retry.retry_sending_provider
        )
        retry_from_email = existing_retry.retry_from_email
    else:
        retry_sending_method = (
            retry_config.get_provider_display() if retry_config is not None and retry_config.pk else ""
        )
        retry_from_email = retry_config.from_email if retry_config is not None and retry_config.pk else ""
    route_problem = ""
    if eligibility:
        provider = (
            existing_retry.retry_sending_provider
            if existing_retry is not None
            else getattr(retry_config, "provider", "")
        )
        try:
            assert_alternate_retry_route(eligibility.rejected_sender_provider, provider)
        except RetryRefused as exc:
            route_problem = exc.reason.value
    return {
        "route_problem": route_problem,
        "sender_rejection": eligibility and eligibility.rejected_sender_provider is not None,
        "original_provider": dict(EmailServiceConfig.Provider.choices).get(
            eligibility.rejected_sender_provider if eligibility else None, "Unverified"
        ),
        "retry_sending_method": retry_sending_method,
        "retry_from_email": retry_from_email,
        "retry_delivery_snapshot": retry_delivery_snapshot_token(retry_config) if retry_config is not None else "",
    }
