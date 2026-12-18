"""Account-linked (``member_profile``) answers: the value is read from the CURRENT account at submit time and
snapshotted; the client only says what it displayed, and submitting never writes to the account.

- text and full name: ``{"expected": <value shown>}``; a different current value is ``account_value_changed`` (409).
- email / phone: ``{"contact_id": <uuid> | null}``; the contact must belong to the signed-in member. Verification
  requires a verified account contact and, when account verification alone is insufficient, a fresh form proof.
The contact id is never stored: the snapshot keeps the address or number and its verification state.
"""

import uuid

from apps.dynamic_forms.services.schema import PROFILE_MEMBER_ATTRS, resolved_config
from apps.dynamic_forms.services.submissions.common.versions import accepts_account_verified, requires_verification

from .contacts import PROOF_KEYS, form_code_answer, proof_fields
from .context import CHANGED, INVALID, UNVERIFIED, AnswerOutcome, FieldProblem, normalized

RELOAD_MESSAGE = "This answer comes from your account. Reload the form and try again."
CHANGED_MESSAGE = "Your account information changed. Review the updated value."
NAME_PARTS = ("first", "middle", "last")
NAME_ATTRS = {"first": "first_name", "middle": "middle_name", "last": "last_name"}
CONTACT_MESSAGES = {
    "email": "Choose an email address from your account.",
    "phone": "Choose a phone number from your account.",
}
UNVERIFIED_MESSAGES = {
    "email": "Verify this email address in your account before submitting.",
    "phone": "Verify this phone number in your account before submitting.",
}


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _expected(raw, *, keys: frozenset):
    """The ``expected`` value of a raw answer (``None`` when absent); refuses any other shape."""
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) - keys:
        raise FieldProblem(INVALID, RELOAD_MESSAGE)
    return raw.get("expected")


def _text_answer(item: dict, raw, member) -> AnswerOutcome:
    expected = _expected(raw, keys=frozenset({"expected"}))
    if expected is not None and not isinstance(expected, str):
        raise FieldProblem(INVALID, RELOAD_MESSAGE)
    account = item.get("account") if isinstance(item.get("account"), dict) else {}
    attr = PROFILE_MEMBER_ATTRS.get(account.get("profile_field"))
    if attr is None:
        raise FieldProblem(INVALID, RELOAD_MESSAGE)
    current = _text(getattr(member, attr, ""))
    if _text(expected) != current:
        raise FieldProblem(CHANGED, CHANGED_MESSAGE)
    return AnswerOutcome(value=current or None)


def _full_name_answer(item: dict, raw, member) -> AnswerOutcome:
    expected = _expected(raw, keys=frozenset({"expected"})) or {}
    if not isinstance(expected, dict) or set(expected) - set(NAME_PARTS):
        raise FieldProblem(INVALID, RELOAD_MESSAGE)
    show_middle = resolved_config(item).get("show_middle") is not False
    current = {part: _text(getattr(member, attr, "")) for part, attr in NAME_ATTRS.items()}
    if not show_middle:
        current["middle"] = ""
    compared = NAME_PARTS if show_middle else ("first", "last")
    if any(_text(expected.get(part)) != current[part] for part in compared):
        raise FieldProblem(CHANGED, CHANGED_MESSAGE)
    return AnswerOutcome(value=current if any(current.values()) else None)


def _owned_contact(type_: str, contact_id, member):
    from apps.authn.models import ContactEmail, ContactPhone

    if contact_id is None or contact_id == "":
        return None
    try:
        parsed = uuid.UUID(str(contact_id))
    except ValueError:
        raise FieldProblem(INVALID, CONTACT_MESSAGES[type_]) from None
    model = ContactEmail if type_ == "email" else ContactPhone
    contact = model.objects.filter(pk=parsed, member=member).first()
    if contact is None:
        raise FieldProblem(INVALID, CONTACT_MESSAGES[type_])
    return contact


def _contact_answer(item: dict, raw, member) -> AnswerOutcome:
    if raw is None:
        return AnswerOutcome()
    type_ = item["type"]
    fresh = requires_verification(item) and not accepts_account_verified(item)
    keys = {"contact_id"} | PROOF_KEYS if fresh else {"contact_id"}
    if not isinstance(raw, dict) or set(raw) - keys:
        raise FieldProblem(INVALID, CONTACT_MESSAGES[type_])
    contact = _owned_contact(type_, raw.get("contact_id"), member)
    if contact is None:
        return AnswerOutcome()
    value = normalized(item, contact.email_address if type_ == "email" else contact.phone_number)
    if requires_verification(item) and not contact.verified:
        raise FieldProblem(UNVERIFIED, UNVERIFIED_MESSAGES[type_])
    if fresh:
        return form_code_answer(item, value, *proof_fields(raw))
    verification = "account_contact" if contact.verified else "none"
    return AnswerOutcome(value=value, extras={"verified": contact.verified, "verification": verification})


def account_answer(ctx, item: dict, raw) -> AnswerOutcome:
    member = ctx.member
    if member is None:
        raise FieldProblem(INVALID, "Sign in to answer this question.")
    if item["type"] in ("email", "phone"):
        return _contact_answer(item, raw, member)
    if item["type"] == "full_name":
        return _full_name_answer(item, raw, member)
    return _text_answer(item, raw, member)
