from __future__ import annotations

import logging

from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.utils import timezone

from apps.authn.models.security import EmailAuthChallenge
from apps.authn.services.email.auth_email import normalize_email
from apps.core.services.background_jobs.delivery import deferral_of

from .degradation import max_attempts_for, recent_email_failures
from .queries import assert_within_limit, expire_queryset, require_guest_scope

logger = logging.getLogger(__name__)
# The delivery-rate limiter held the code back (the provider asked to wait, or a limit is reached): nothing was sent.
BUSY_MESSAGE = "Email delivery is busy right now; please try again in about {seconds} seconds."


@transaction.atomic
def create_challenge_record(
    *,
    member,
    purpose: str,
    target_email: str,
    context_identifier: str = "",
    pending_password: str = "",
    registration_token_hash: str = "",
) -> tuple[EmailAuthChallenge, str]:
    import apps.authn.services.email.challenges as api

    if member is None and purpose not in EmailAuthChallenge.GUEST_PURPOSES:
        raise ValueError(f"An email challenge for {purpose!r} needs a member.")
    require_guest_scope(purposes=[purpose], context_identifier=context_identifier)
    normalized_email = normalize_email(target_email)
    now = timezone.now()
    assert_within_limit(
        member=member,
        purpose=purpose,
        target_email=normalized_email,
        now=now,
        context_identifier=context_identifier,
    )
    expire_queryset(
        EmailAuthChallenge.objects.filter(
            member=member,
            purpose=purpose,
            target_email__iexact=normalized_email,
            context_identifier=context_identifier,
            status__in=[
                EmailAuthChallenge.Status.PENDING,
                EmailAuthChallenge.Status.VERIFIED,
            ],
        )
    )

    # A destination with many recent failed guesses gets single-guess codes (per destination, all purposes).
    max_attempts = max_attempts_for(recent_email_failures(normalized_email, now=now), api.MAX_VERIFY_ATTEMPTS)

    code = api._random_code()
    challenge = EmailAuthChallenge.objects.create(
        member=member,
        purpose=purpose,
        target_email=normalized_email,
        context_identifier=context_identifier,
        code_hash=make_password(code),
        expires_at=now + api.CHALLENGE_TTL,
        max_attempts=max_attempts,
        last_sent_at=now,
        pending_password=pending_password,
        registration_token_hash=registration_token_hash,
    )
    return challenge, code


def _delivery_outcome(exc: Exception) -> str:
    """The provider's verdict when it proves the email was rejected; otherwise uncertain.

    Provider-neutral EmailDeliveryError inherits this contract, covering both SES
    and SMTP. Untyped or unknown metadata cannot prove rejection.
    """
    from apps.core.services.aws.provider_outcomes import (
        PROVIDER_OUTCOME_PERMANENT,
        PROVIDER_OUTCOME_TRANSIENT,
        PROVIDER_OUTCOME_UNCERTAIN,
        ProviderDeliveryError,
    )

    if isinstance(exc, ProviderDeliveryError) and exc.outcome in {
        PROVIDER_OUTCOME_PERMANENT,
        PROVIDER_OUTCOME_TRANSIENT,
    }:
        return exc.outcome
    return PROVIDER_OUTCOME_UNCERTAIN


def issue_email_challenge(
    *,
    member,
    purpose: str,
    target_email: str,
    link_flow: str | None = None,
    link_source: str | None = None,
    link_event: str | None = None,
    context_identifier: str = "",
    pending_password: str = "",
    registration_token_hash: str = "",
) -> EmailAuthChallenge:
    """Create a challenge for ``member`` and email its code.

    ``member`` may be ``None`` only for a guest purpose (``EmailAuthChallenge.GUEST_PURPOSES``: a form-scoped proof),
    which also needs a ``context_identifier``; verify and consume it with the same member (or ``None``) and context.

    ``pending_password``/``registration_token_hash`` bind a password chosen at /register/ to this challenge: it is
    applied only when the same registration's token accompanies the code (see ``_complete_registration``).
    """
    import apps.authn.services.email.challenges as api
    from apps.authn.services.email.send_email import send_verification_email
    from apps.authn.services.send_verification.guard.outcomes import record_otp_challenge
    from apps.core.services.aws.provider_outcomes import PROVIDER_OUTCOME_UNCERTAIN

    challenge, plain_code = create_challenge_record(
        member=member,
        purpose=purpose,
        target_email=target_email,
        context_identifier=context_identifier,
        pending_password=pending_password,
        registration_token_hash=registration_token_hash,
    )

    try:
        record_otp_challenge(str(challenge.pk))
        send_verification_email(
            recipient=challenge.target_email,
            code=plain_code,
            purpose=purpose,
            link_flow=link_flow,
            link_source=link_source,
            link_event=link_event,
        )
    except Exception as exc:
        logger.exception("Failed to send verification email")
        outcome = _delivery_outcome(exc)
        if outcome != PROVIDER_OUTCOME_UNCERTAIN:
            with transaction.atomic():
                EmailAuthChallenge.objects.filter(pk=challenge.pk).delete()
        deferred = deferral_of(exc)
        raise api.AuthChallengeDeliveryError(
            BUSY_MESSAGE.format(seconds=max(1, deferred.retry_after))
            if deferred
            else "Failed to send verification email.",
            outcome=outcome,
            challenge_id=str(challenge.pk),
            retry_after=deferred.retry_after if deferred else None,
        ) from exc

    return challenge
