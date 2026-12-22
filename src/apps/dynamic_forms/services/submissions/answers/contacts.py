"""Typed-in (``user_input``) email and phone answers, and their verification when the question requires it.

Encodings: a plain string, or ``{"value", "challenge_id", "verification_token"}`` (token for email only). Requiredness
and verification are independent: an optional verified question may be blank, but a supplied value must be verified
by one of, in order: the same value already verified on the response being edited; the signed-in member's matching
VERIFIED account contact (when the question accepts account-verified contacts); or a form proof, which is consumed
later inside the submission's transaction. The client's claims are never trusted on their own.
"""

from apps.dynamic_forms.services.schema import us_phone_e164
from apps.dynamic_forms.services.submissions.common.versions import accepts_account_verified, requires_verification
from apps.dynamic_forms.services.verification.proofs import ProofClaim

from .context import INVALID, UNVERIFIED, AnswerOutcome, FieldProblem, normalized

PROOF_KEYS = frozenset({"challenge_id", "verification_token"})
MAX_PROOF_LENGTH = 512
VERIFIED_KINDS = ("account_contact", "form_code")
SHAPE_MESSAGE = "This answer is not valid. Reload the form and try again."
UNVERIFIED_MESSAGES = {
    "email": "Verify this email address before submitting.",
    "phone": "Verify this phone number before submitting.",
}


def _proof_text(raw: dict, key: str) -> str:
    value = raw.get(key)
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > MAX_PROOF_LENGTH or "\x00" in value:
        raise FieldProblem(INVALID, SHAPE_MESSAGE)
    return value.strip()


def proof_fields(raw: dict) -> tuple[str, str]:
    return _proof_text(raw, "challenge_id"), _proof_text(raw, "verification_token")


def account_has_verified(member, type_: str, value: str) -> bool:
    """Whether ``member`` owns a VERIFIED account contact equal to the normalized ``value``."""
    from apps.authn.models import ContactEmail, ContactPhone

    if member is None:
        return False
    if type_ == "email":
        return ContactEmail.objects.filter(member=member, verified=True, email_address__iexact=value).exists()
    return ContactPhone.objects.filter(member=member, verified=True, phone_number=value).exists()


def _kept_verification(ctx, item: dict, value: str) -> str | None:
    """The verification kind of an unchanged, previously verified value of the response being edited."""
    previous = ctx.previous_entries.get(item["id"])
    if not previous or previous.get("value") != value or previous.get("verified") is not True:
        return None
    kind = previous.get("verification")
    return kind if kind in VERIFIED_KINDS else None


def form_code_answer(item: dict, value: str, challenge_id: str, token: str) -> AnswerOutcome:
    """Bind the supplied proof to the actual normalized value for consumption inside the transaction."""
    type_ = item["type"]
    if not challenge_id or (type_ == "email" and not token):
        raise FieldProblem(UNVERIFIED, UNVERIFIED_MESSAGES[type_])
    destination = value if type_ == "email" else us_phone_e164(value)
    claim = ProofClaim(item_id=item["id"], kind=type_, destination=destination, challenge_id=challenge_id, token=token)
    return AnswerOutcome(value=value, extras={"verified": True, "verification": "form_code"}, claim=claim)


def contact_answer(ctx, item: dict, raw) -> AnswerOutcome:
    if isinstance(raw, dict):
        if set(raw) - {"value"} - PROOF_KEYS:
            raise FieldProblem(INVALID, SHAPE_MESSAGE)
        challenge_id, token = proof_fields(raw)
        raw = raw.get("value")
    else:
        challenge_id, token = "", ""
    value = normalized(item, raw)
    if value is None or not requires_verification(item):
        return AnswerOutcome(value=value)
    type_ = item["type"]
    kept = _kept_verification(ctx, item, value)
    if kept:
        return AnswerOutcome(value=value, extras={"verified": True, "verification": kept})
    if accepts_account_verified(item) and account_has_verified(ctx.member, type_, value):
        return AnswerOutcome(value=value, extras={"verified": True, "verification": "account_contact"})
    return form_code_answer(item, value, challenge_id, token)
