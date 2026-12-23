"""Copy a campaign into a new editable draft: its message and audience, nothing of its send."""

import re

from django.db import transaction

from apps.core.models import EmailServiceConfig
from apps.mail.models import EmailCampaign

from .retry import assert_retry_campaign_eligible, retry_eligibility_for
from .retry_delivery import retry_delivery_snapshot, retry_delivery_snapshot_token
from .retry_reasons import RetryReason, RetryRefused
from .retry_route import assert_alternate_retry_route

AUDIENCE_CHOICES = ("same", "manual", "retry")

# What a copy keeps. Status, the counters, sent_at, sent_by and error_message start over; recipient logs and
# login links belong to the send that created them and are never copied.
COPIED_FIELDS = (
    "subject",
    "body",
    "login_redirect_path",
    "login_link_validity_days",
    "login_link_reusable",
    "include_unsubscribe_header",
    "audience_type",
    "event_id",
    "member_email_scope",
    "manual_emails",
    "exclude_audience_type",
    "exclude_member_email_scope",
    "exclude_event_id",
    "exclude_ticket_id",
)
# An empty Manual Emails audience with no exclusions, for sending the same email to further addresses.
NEW_MANUAL_AUDIENCE = {
    "audience_type": "manual",
    "event_id": None,
    "manual_emails": "",
    "exclude_audience_type": "",
    "exclude_member_email_scope": "primary",
    "exclude_event_id": None,
    "exclude_ticket_id": "",
}
NAME_MAX_LENGTH = EmailCampaign._meta.get_field("name").max_length
UNTITLED = "Untitled"
# A copy is named like a file system names one: "<base> (1)", "<base> (2)", with the lowest number no campaign uses.
# The base is the original's name without what earlier copies added: any run of leading "Copy of" (the former
# naming, in any letter case) and one trailing " (N)". "Copy office hours" keeps its words.
_COPY_PREFIX_RE = re.compile(r"^(?:copy\s+of\b\s*)+", re.IGNORECASE)
_NUMBER_SUFFIX_RE = re.compile(r"\s*\(\d+\)$")
# Room kept for the suffix when the base is cut to the name field: " (9999)".
_SUFFIX_RESERVE = 7


def base_name(name: str) -> str:
    """*name* without leading ``Copy of`` prefixes and a trailing ``(N)``, or ``Untitled`` when nothing is left."""
    stripped = _NUMBER_SUFFIX_RE.sub("", _COPY_PREFIX_RE.sub("", (name or "").strip())).strip()
    return stripped or UNTITLED


def copy_name(name: str) -> str:
    """``<base> (N)`` with the lowest N that no existing campaign name carries (compared ignoring letter case).

    Querying the names that start with the base is one query however many copies exist. A long base is cut so the
    suffix fits the name field.
    """
    base = base_name(name)[: NAME_MAX_LENGTH - _SUFFIX_RESERVE]
    taken = {
        existing.lower()
        for existing in EmailCampaign.objects.filter(name__istartswith=base).values_list("name", flat=True)
    }
    number = 1
    while f"{base} ({number})".lower() in taken:
        number += 1
    return f"{base} ({number})"


def duplicate_campaign(campaign, *, name: str = "", new_manual_audience: bool = False) -> EmailCampaign:
    """A new draft with *campaign*'s subject, body, settings and audience.

    With ``new_manual_audience`` the draft starts with an empty Manual Emails list instead (and no exclusions):
    the way to send the same email to more people, since a campaign that has been sent is locked.
    """
    if campaign.retry_source_campaign_id:
        raise RetryRefused(RetryReason.RETRY_COPY)
    values = {field: getattr(campaign, field) for field in COPIED_FIELDS}
    if new_manual_audience:
        values.update(NEW_MANUAL_AUDIENCE)
    copy = EmailCampaign.objects.create(name=(name.strip() or copy_name(campaign.name))[:NAME_MAX_LENGTH], **values)
    if not new_manual_audience:
        copy.selected_members.set(campaign.selected_members.all())
        copy.exclude_members.set(campaign.exclude_members.all())
    return copy


def create_retry_campaign(
    campaign, raw_address, *, name: str = "", expected_delivery_snapshot: str = ""
) -> tuple[EmailCampaign, bool]:
    """Create the one idempotent retry for ``campaign``/``raw_address``.

    Locking the source/contact/evidence/config rows makes the decision and insert one transaction.  The conditional
    database uniqueness constraint is the final guard for concurrent requests on databases where row locks are
    weaker.  A repeated POST returns the already-created retry instead of creating another sendable draft.
    """
    with transaction.atomic():
        source = EmailCampaign.objects.select_for_update().get(pk=campaign.pk)
        eligibility = retry_eligibility_for(source, raw_address, lock=True)
        if eligibility is None:
            raise RetryRefused(RetryReason.INELIGIBLE_ADDRESS)
        existing = EmailCampaign.objects.filter(retry_source_campaign=source, retry_address=eligibility.address).first()
        if existing is not None:
            # Idempotent resubmission opens the original snapshot even if the site's global method has since moved.
            assert_retry_campaign_eligible(existing)
            return existing, False
        values = {field: getattr(source, field) for field in COPIED_FIELDS}
        values.update(NEW_MANUAL_AUDIENCE)
        values.update(
            name=(name.strip() or copy_name(source.name))[:NAME_MAX_LENGTH],
            manual_emails=eligibility.address,
            **retry_delivery_snapshot(
                lock=True,
                expected_token=expected_delivery_snapshot,
                rejected_sender_provider=eligibility.rejected_sender_provider,
            ),
        )
        retry, created = EmailCampaign.objects.get_or_create(
            retry_source_campaign=source,
            retry_address=eligibility.address,
            defaults=values,
        )
    return retry, created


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
