"""A password chosen at /register/ applies only for the caller that chose it.

/register/ is open to anyone, and the person who later proves they own the address may be someone else. So the chosen
password never goes on the pending member: /register/ stores its hash on the REGISTER challenge together with the
SHA-256 of a random token returned only to that caller. Verifying the code applies the password only when the same
token comes back with it. Any other verification (the passwordless email-code flow, the emailed link opened in
another browser, a code from someone else's /register/ for the same address) activates the account without a usable
password, so nobody can pre-set a password on an address they do not own.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

from django.contrib.auth.hashers import make_password

from apps.authn.models.security import EmailAuthChallenge

REGISTER = EmailAuthChallenge.Purpose.REGISTER


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_registration_token() -> tuple[str, str]:
    """A fresh token for the /register/ caller, and the digest stored on its challenge."""
    token = secrets.token_urlsafe(32)
    return token, token_digest(token)


def latest_registration_secret(member, target_email: str) -> tuple[str, str]:
    """Password hash and token digest of the newest /register/ challenge, carried over when its code is resent."""
    challenges = EmailAuthChallenge.objects.filter(member=member, purpose=REGISTER, target_email__iexact=target_email)
    challenges = challenges.exclude(pending_password="")  # nosec B106 - filters on an empty hash, not a credential
    challenge = challenges.order_by("-created_at").first()
    if challenge is None:
        return "", ""
    return challenge.pending_password, challenge.registration_token_hash


def password_for_activation(challenge, registration_token) -> str:
    """Password hash a verified REGISTER challenge activates the account with: the chosen one, or an unusable one."""
    if (
        challenge.pending_password
        and challenge.registration_token_hash
        and isinstance(registration_token, str)
        and registration_token
        and hmac.compare_digest(token_digest(registration_token), challenge.registration_token_hash)
    ):
        return challenge.pending_password
    return make_password(None)


def forget_registration_secrets(member) -> None:
    """Drop the stored password hashes once the registration is complete."""
    stored = EmailAuthChallenge.objects.filter(member=member, purpose=REGISTER)
    stored = stored.exclude(pending_password="")  # nosec B106 - filters on an empty hash, not a credential
    stored.update(pending_password="", registration_token_hash="")  # nosec B106 - clears stored hashes
