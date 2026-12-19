"""Who is responding: the signed-in member, or the guest's browser session.

Proofs, temporary uploads, idempotency keys and drafts are bound to the principal. A member's principal is the
member; a guest's is a keyed hash of the Django session key (``hash_value``, the digest the send-verification guard
uses), so the session cookie itself is never stored. The session is created when a guest has none yet.

Rows are LINKED to the member only on forms that need a signed-in respondent (Login Required / Restricted,
DESIGN 11). On a public form a signed-in visitor's rows carry ``guest_ref`` = a keyed hash of the member id instead
of the member, so the response stays unlinked while retries, uploads and proofs still recognise the same person.

Both references are hashed under their own prefix. Django accepts ANY cookie value of 8+ characters as a session
key without loading it, so an unprefixed session hash would let a visitor whose cookie reads
``dynamic-form-member:<member id>`` become that member's public-form principal.
"""

from dataclasses import dataclass

from apps.authn.services.send_verification.rules.hashing import hash_value
from apps.dynamic_forms.constants import MEMBER_ACCESS_MODES

_MEMBER_REF_PREFIX = "dynamic-form-member:"
_SESSION_REF_PREFIX = "dynamic-form-session:"


@dataclass(frozen=True)
class Principal:
    member: object | None
    ref: str

    @property
    def is_guest(self) -> bool:
        return self.member is None

    @property
    def context_key(self) -> str:
        """The principal part of a proof context (DESIGN 5.7): the member id, else the hashed session key."""
        return str(self.member.pk) if self.member is not None else self.ref


def request_member(request):
    """The authenticated member of ``request``, or ``None`` (never ``AnonymousUser``)."""
    user = getattr(request, "user", None)
    return user if user is not None and getattr(user, "is_authenticated", False) else None


def principal_for_request(request) -> Principal:
    member = request_member(request)
    if member is not None:
        return Principal(member=member, ref=hash_value(f"{_MEMBER_REF_PREFIX}{member.pk}"))
    session = request.session
    if not session.session_key:
        session.save()
    return Principal(member=None, ref=hash_value(f"{_SESSION_REF_PREFIX}{session.session_key}"))


def links_member(form, principal: Principal) -> bool:
    """Whether rows of ``principal`` on ``form`` store the member (member-only forms) or stay unlinked."""
    return principal.member is not None and form.access_mode in MEMBER_ACCESS_MODES


def owner_fields(form, principal: Principal) -> dict:
    """``member`` / ``guest_ref`` values for a new response or upload of ``principal``."""
    if links_member(form, principal):
        return {"member": principal.member, "guest_ref": ""}
    return {"member": None, "guest_ref": principal.ref}


def owner_lookup(form, principal: Principal) -> dict:
    """Filter keyword arguments matching the rows ``principal`` owns on ``form``."""
    if links_member(form, principal):
        return {"member": principal.member}
    return {"member__isnull": True, "guest_ref": principal.ref}


def owns(record, form, principal: Principal) -> bool:
    """Whether the response or upload ``record`` belongs to ``principal``."""
    if links_member(form, principal):
        return record.member_id == principal.member.pk
    return record.member_id is None and bool(record.guest_ref) and record.guest_ref == principal.ref
