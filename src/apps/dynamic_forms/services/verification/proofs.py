"""Consuming form proofs at submit. Runs inside the submission's transaction: if the submission fails afterwards,
the consumption rolls back with it and the respondent can retry with the same proof."""

from dataclasses import dataclass

from .context import PURPOSE, context_identifier

EXPIRED_MESSAGES = {
    "email": "Your verification of this email address has expired. Verify it again.",
    "phone": "Your verification of this phone number has expired. Verify it again.",
}


@dataclass(frozen=True)
class ProofClaim:
    """A respondent's claim that ``destination`` was verified for question ``item_id``.

    ``destination`` is the lower-cased email address or the E.164 phone number; ``token`` is the email
    verification token (phones are identified by the verified challenge alone)."""

    item_id: str
    kind: str
    destination: str
    challenge_id: str
    token: str = ""


def _consume(claim: ProofClaim, *, member, context: str) -> None:
    if claim.kind == "email":
        from apps.authn.services.email.challenges import consume_verification_token

        consume_verification_token(
            purpose=PURPOSE,
            verification_token=claim.token,
            member=member,
            target_email=claim.destination,
            context_identifier=context,
            challenge_id=claim.challenge_id,
        )
        return
    from apps.authn.services.sms import consume_verified_phone_challenge

    consume_verified_phone_challenge(
        phone_number=claim.destination,
        purpose=PURPOSE,
        member=member,
        context_identifier=context,
        challenge_id=claim.challenge_id,
    )


def consume_claims(claims, *, form, version, principal) -> dict[str, list[str]]:
    """Consume every claim once; returns field errors for the ones that are invalid, expired or already used."""
    from apps.authn.services.email.challenges import AuthChallengeInvalid
    from apps.authn.services.sms import PhoneVerificationInvalid

    errors: dict[str, list[str]] = {}
    for claim in claims:
        context = context_identifier(form, version, claim.item_id, principal)
        try:
            _consume(claim, member=principal.member, context=context)
        except (AuthChallengeInvalid, PhoneVerificationInvalid):
            errors[claim.item_id] = [EXPIRED_MESSAGES[claim.kind]]
    return errors
