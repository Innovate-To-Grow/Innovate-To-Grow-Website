"""Confirm profile edits via a verified contact using a dedicated ``account_update`` email or SMS code.

Verification consumes the code and issues a grant in one transaction. Only the confirming login session can
reuse the grant, and ``session_revocation`` revokes it with the member's sessions.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from django.utils import timezone

from apps.authn.models import AccountStepUpGrant, ContactEmail, ContactPhone
from apps.authn.services.email.auth_email import normalize_email

from .channel_select import mask_email, mask_phone

STEP_UP_PURPOSE = "account_update"  # in EmailAuthChallenge.Purpose and PhoneVerificationChallenge.Purpose
GRANT_TTL = timedelta(minutes=10)
MAX_GRANT_LENGTH = 512
SMS_REGION = "1-US"  # SMS is delivered to US numbers only
KIND_EMAIL = "email"
KIND_PHONE = "phone"
CONTACT_INVALID = "Choose a verified email address or phone number from your account."


class StepUpContactError(ValueError):
    """The named contact is not a verified email or (US) phone of this member."""


class StepUpRequired(Exception):
    """No valid step-up grant: the member must confirm their identity first."""


@dataclass(frozen=True)
class StepUpTarget:
    """A verified contact a step-up code can go to: ``destination`` is the normalized email or E.164 number."""

    kind: str  # "email" | "phone" (the send-verification destination kinds)
    contact_id: str
    destination: str
    masked: str

    @property
    def channel(self) -> str:
        return "sms" if self.kind == KIND_PHONE else "email"


def step_up_context(member) -> str:
    """The OTP context of a step-up code (the SMS bridge derives the same ``<purpose>:<member id>``)."""
    return f"{STEP_UP_PURPOSE}:{member.pk}"


def _email_target(contact) -> StepUpTarget:
    address = normalize_email(contact.email_address)
    return StepUpTarget(KIND_EMAIL, str(contact.pk), address, mask_email(address))


def _phone_target(contact) -> StepUpTarget:
    e164 = contact.to_e164()
    return StepUpTarget(KIND_PHONE, str(contact.pk), e164, mask_phone(e164))


def trusted_step_up_targets(member) -> list[StepUpTarget]:
    """Every channel the member can confirm with: verified emails (primary first), then verified US phones."""
    emails = sorted(
        ContactEmail.objects.filter(member=member, verified=True),
        key=lambda contact: (contact.email_type != "primary", contact.created_at),
    )
    phones = ContactPhone.objects.filter(member=member, verified=True, region=SMS_REGION).order_by("created_at")
    return [*(_email_target(contact) for contact in emails), *(_phone_target(contact) for contact in phones)]


def resolve_step_up_target(member, *, contact_kind, contact_id) -> StepUpTarget:
    """The member's own VERIFIED contact named by ``contact_kind`` + ``contact_id``; ``StepUpContactError`` otherwise."""
    try:
        parsed = UUID(str(contact_id))
    except (TypeError, ValueError, AttributeError):
        raise StepUpContactError(CONTACT_INVALID) from None
    if member is None or not getattr(member, "is_authenticated", False):
        raise StepUpContactError(CONTACT_INVALID)
    if contact_kind == KIND_EMAIL:
        contact = ContactEmail.objects.filter(pk=parsed, member=member, verified=True).first()
        if contact is not None:
            return _email_target(contact)
    elif contact_kind == KIND_PHONE:
        contact = ContactPhone.objects.filter(pk=parsed, member=member, verified=True, region=SMS_REGION).first()
        if contact is not None:
            return _phone_target(contact)
    raise StepUpContactError(CONTACT_INVALID)


def request_step_up_code(*, member, contact_kind, contact_id) -> dict:
    """Send a step-up code; returns ``{"challenge_id", "channel", "destination"}`` (masked destination, no code)."""
    target = resolve_step_up_target(member, contact_kind=contact_kind, contact_id=contact_id)
    if target.kind == KIND_EMAIL:
        from apps.authn.services.email.challenges import issue_email_challenge

        challenge = issue_email_challenge(
            member=member,
            purpose=STEP_UP_PURPOSE,
            target_email=target.destination,
            context_identifier=step_up_context(member),
        )
        challenge_id = str(challenge.pk)
    else:
        from .sms_password import request_sms_password_code

        challenge_id = request_sms_password_code(member=member, e164=target.destination, purpose=STEP_UP_PURPOSE)
    return {"challenge_id": challenge_id, "channel": target.channel, "destination": target.masked}


def verify_step_up_code(
    *, member, session_id: str, contact_kind, contact_id, challenge_id, code
) -> tuple[str, datetime]:
    """Consume a step-up code (single use) and create a grant in the same transaction; returns ``(secret, expires_at)``.

    Raises ``StepUpContactError``, ``AuthChallengeInvalid``/``Throttled`` (email) or ``PhoneVerificationInvalid``/
    ``Throttled`` (SMS); a wrong guess is committed before the error is raised.
    """
    target = resolve_step_up_target(member, contact_kind=contact_kind, contact_id=contact_id)

    def create_grant(_challenge) -> tuple[str, datetime]:
        return _create_grant(member, session_id=session_id, channel=target.channel)

    if target.kind == KIND_EMAIL:
        from apps.authn.services.email.challenges import verify_email_code_for_purposes

        return verify_email_code_for_purposes(
            purposes=[STEP_UP_PURPOSE],
            target_email=target.destination,
            code=code,
            member=member,
            approved_callback=create_grant,
            challenge_id=challenge_id,
            context_identifier=step_up_context(member),
        )
    from apps.authn.services.sms import check_phone_verification

    return check_phone_verification(
        target.destination,
        code,
        challenge_id=challenge_id,
        purpose=STEP_UP_PURPOSE,
        member=member,
        context_identifier=step_up_context(member),
        consume=True,
        approved_callback=create_grant,
    )


def hash_grant_secret(value: str, *, session_id: str) -> str:
    """Bind the secret to the verified JWT session without storing the token or session identifier."""
    if not isinstance(session_id, str) or not session_id:
        raise StepUpRequired()
    return hashlib.sha256(f"{session_id}:{value}".encode()).hexdigest()


def _create_grant(member, *, session_id: str, channel: str) -> tuple[str, datetime]:
    now = timezone.now()
    AccountStepUpGrant.objects.filter(member=member, expires_at__lte=now).delete()  # spent: keep only live grants
    value = secrets.token_urlsafe(32)
    expires_at = now + GRANT_TTL
    AccountStepUpGrant.objects.create(
        member=member,
        secret_hash=hash_grant_secret(value, session_id=session_id),
        purpose=AccountStepUpGrant.Purpose.PROFILE_UPDATE,
        channel=channel,
        expires_at=expires_at,
    )
    return value, expires_at


def check_step_up_grant(member, secret, *, session_id: str, for_update: bool = False) -> AccountStepUpGrant:
    """The member's live grant for this session and secret; ``StepUpRequired`` otherwise."""
    signed_in = member is not None and getattr(member, "is_authenticated", False)
    if not signed_in or not isinstance(secret, str) or not secret or len(secret) > MAX_GRANT_LENGTH:
        raise StepUpRequired()
    try:
        digest = hash_grant_secret(secret, session_id=session_id)
    except UnicodeEncodeError:
        raise StepUpRequired() from None
    grants = AccountStepUpGrant.objects.filter(
        member=member,
        purpose=AccountStepUpGrant.Purpose.PROFILE_UPDATE,
        revoked_at__isnull=True,
        expires_at__gt=timezone.now(),
    )
    if for_update:
        grants = grants.select_for_update()
    for grant in grants:
        if hmac.compare_digest(grant.secret_hash, digest):
            return grant
    raise StepUpRequired()
