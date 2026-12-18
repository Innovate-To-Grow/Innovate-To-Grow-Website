"""Account-linked (``member_profile``) answers: the value is read from the CURRENT account at submit time and
snapshotted; the client only says what it displayed, and submitting never writes to the account.

- text and full name: ``{"expected": <value shown>}``; a different current value is ``account_value_changed`` (409).
- email / phone: ``{"contact_id": <uuid> | null}``; the contact must belong to the signed-in member. Its account
  verification is authoritative (no form code); a question requiring verification needs a VERIFIED contact.
The contact id is never stored: the snapshot keeps the address or number and its verification state.
"""

import uuid

from apps.dynamic_forms.services.schema import PROFILE_MEMBER_ATTRS, resolved_config
from apps.dynamic_forms.services.submissions.common.versions import requires_verification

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


def _owned_contact(type_: str, raw, member):
    from apps.authn.models import ContactEmail, ContactPhone

    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) - {"contact_id"}:
        raise FieldProblem(INVALID, CONTACT_MESSAGES[type_])
    contact_id = raw.get("contact_id")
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
    type_ = item["type"]
    contact = _owned_contact(type_, raw, member)
    if contact is None:
        return AnswerOutcome()
    value = normalized(item, contact.email_address if type_ == "email" else contact.phone_number)
    if requires_verification(item) and not contact.verified:
        raise FieldProblem(UNVERIFIED, UNVERIFIED_MESSAGES[type_])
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
