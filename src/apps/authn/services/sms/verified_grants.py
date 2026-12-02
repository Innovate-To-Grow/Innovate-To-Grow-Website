"""Consuming a verified phone grant: the second step after ``check_phone_verification(..., consume=False)``."""

from __future__ import annotations

from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.authn.models import PhoneVerificationChallenge

from .errors import PhoneVerificationInvalid


def consume_verified_phone_challenge(
    *,
    phone_number: str,
    purpose: str,
    member,
    context_identifier: str,
    challenge_id=None,
    compatibility_context_identifiers: tuple[str, ...] = (),
) -> PhoneVerificationChallenge:
    """Consume a verified grant inside the caller's database transaction.

    Event registration uses this two-step form so code verification and form
    submission can be separate HTTP requests without falling back to cache.
    ``challenge_id`` may be omitted for one compatibility release.

    An expired grant is marked expired in its own committed step, so the refusal does not roll that back.
    """
    with transaction.atomic():
        challenge = _consume(
            phone_number=phone_number,
            purpose=purpose,
            member=member,
            context_identifier=context_identifier,
            challenge_id=challenge_id,
            compatibility_context_identifiers=compatibility_context_identifiers,
        )
    if challenge is None:
        raise PhoneVerificationInvalid("Verification proof is invalid or has expired.")
    return challenge


def _consume(
    *,
    phone_number,
    purpose,
    member,
    context_identifier,
    challenge_id,
    compatibility_context_identifiers,
) -> PhoneVerificationChallenge | None:
    """The locked lookup and update; ``None`` when there is nothing valid to consume (an expired grant is saved)."""
    allowed_contexts = (
        str(context_identifier),
        *(str(value) for value in compatibility_context_identifiers),
    )
    queryset = PhoneVerificationChallenge.objects.select_for_update().filter(
        phone_number=phone_number,
        purpose=purpose,
        member=member,
        context_identifier__in=allowed_contexts,
        status=PhoneVerificationChallenge.Status.VERIFIED,
    )
    if challenge_id:
        try:
            parsed_challenge_id = UUID(str(challenge_id))
        except (ValidationError, ValueError, TypeError) as exc:
            raise PhoneVerificationInvalid("Verification proof is invalid or has expired.") from exc
        queryset = queryset.filter(pk=parsed_challenge_id)
    else:
        queryset = queryset.order_by("-verified_at", "-created_at")

    challenge = queryset.first()
    now = timezone.now()
    if challenge is None or challenge.expires_at <= now:
        if challenge is not None:
            challenge.status = PhoneVerificationChallenge.Status.EXPIRED
            challenge.save(update_fields=["status", "updated_at"])
        return None

    updated = PhoneVerificationChallenge.objects.filter(
        pk=challenge.pk,
        status=PhoneVerificationChallenge.Status.VERIFIED,
        expires_at__gt=now,
    ).update(
        status=PhoneVerificationChallenge.Status.CONSUMED,
        consumed_at=now,
        updated_at=now,
    )
    if not updated:
        return None
    challenge.status = PhoneVerificationChallenge.Status.CONSUMED
    challenge.consumed_at = now
    return challenge
