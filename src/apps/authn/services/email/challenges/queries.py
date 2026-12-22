from __future__ import annotations

from collections.abc import Sequence
from datetime import timedelta
from uuid import UUID

from django.utils import timezone

from apps.authn.models.security import EmailAuthChallenge
from apps.authn.services.email.auth_email import normalize_email


def expire_queryset(queryset):
    queryset.exclude(status=EmailAuthChallenge.Status.EXPIRED).update(
        status=EmailAuthChallenge.Status.EXPIRED,
        updated_at=timezone.now(),
    )


def scope_member(queryset, *, purposes: Sequence[str], member):
    """Bind a challenge lookup to ``member``; with no member, to guest rows only for guest purposes.

    Only ``EmailAuthChallenge.GUEST_PURPOSES`` (a form-scoped proof) may belong to no member. A guest lookup there
    matches only guest rows (never a member's code), and every other lookup never matches a guest row, so a guest
    proof can never satisfy a member-bound purpose (the model's check constraint forbids such rows as well).
    """
    if member is not None:
        return queryset.filter(member=member)
    if purposes and set(purposes) <= EmailAuthChallenge.GUEST_PURPOSES:
        return queryset.filter(member__isnull=True)
    return queryset.filter(member__isnull=False)


def require_guest_scope(*, purposes: Sequence[str], context_identifier) -> None:
    """A guest-purpose lookup must name its business context (the form, version, field and principal)."""
    if set(purposes) & EmailAuthChallenge.GUEST_PURPOSES and not context_identifier:
        raise ValueError("A form-scoped email challenge needs its context_identifier.")


def parse_challenge_id(value) -> UUID | None:
    """``value`` as a challenge UUID, or None when it cannot name one (a client-supplied id may be any string)."""
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        return None


def get_latest_pending(*, purpose: str, target_email: str, context_identifier: str | None = None):
    queryset = EmailAuthChallenge.objects.filter(
        purpose=purpose,
        target_email__iexact=target_email,
        status=EmailAuthChallenge.Status.PENDING,
    )
    if context_identifier is not None:
        queryset = queryset.filter(context_identifier=context_identifier)
    return queryset.order_by("-created_at").first()


def get_latest_pending_for_purposes(
    *,
    purposes: Sequence[str],
    target_email: str,
    for_update: bool = False,
    member=None,
    challenge_id=None,
    context_identifier: str | None = None,
):
    queryset = EmailAuthChallenge.objects.filter(
        purpose__in=purposes,
        target_email__iexact=target_email,
        status=EmailAuthChallenge.Status.PENDING,
    )
    queryset = scope_member(queryset, purposes=purposes, member=member)
    if challenge_id is not None:
        parsed_id = parse_challenge_id(challenge_id)
        if parsed_id is None:
            return None  # a malformed id names no challenge: "invalid", never a 500
        queryset = queryset.filter(pk=parsed_id)
    if context_identifier is not None:
        queryset = queryset.filter(context_identifier=context_identifier)
    if for_update:
        # Lock the row so concurrent verification attempts serialize, preventing
        # lost attempt-counter increments and double-verification (no-op on SQLite,
        # effective on PostgreSQL in production).
        queryset = queryset.select_for_update()
    return queryset.order_by("-created_at").first()


def assert_within_limit(*, member, purpose: str, target_email: str, now, context_identifier: str = ""):
    """The per-address hourly count and resend cooldown of ``purpose``. A form-scoped (guest) purpose counts only the
    caller's own codes for the same form, version, question and respondent: a stranger's sends to the same address
    must not lock a guest out (the send-verification guard still caps every address across all callers)."""
    import apps.authn.services.email.challenges as api

    scoped = purpose in EmailAuthChallenge.GUEST_PURPOSES
    context = context_identifier if scoped else None
    cutoff = now - timedelta(hours=1)
    sent = EmailAuthChallenge.objects.filter(
        member=member,
        purpose=purpose,
        target_email__iexact=target_email,
        created_at__gte=cutoff,
    )
    if context is not None:
        sent = sent.filter(context_identifier=context)
    if sent.count() >= api.MAX_CHALLENGES_PER_HOUR:
        raise api.AuthChallengeThrottled("Too many verification codes requested. Please try again later.")

    latest = get_latest_pending(purpose=purpose, target_email=target_email, context_identifier=context)
    if latest and latest.last_sent_at and now - latest.last_sent_at < api.RESEND_COOLDOWN:
        raise api.AuthChallengeThrottled("Please wait before requesting another code.")


def latest_pending_for_input(
    *,
    purposes: Sequence[str],
    target_email: str,
    for_update: bool = False,
    member=None,
    challenge_id=None,
    context_identifier: str | None = None,
):
    return get_latest_pending_for_purposes(
        purposes=purposes,
        target_email=normalize_email(target_email),
        for_update=for_update,
        member=member,
        challenge_id=challenge_id,
        context_identifier=context_identifier,
    )
