"""The address an account-level code (deletion) may be sent to: one the member has verified."""

from __future__ import annotations


def member_verified_email(member) -> str | None:
    """The member's verified address (the primary one when it is verified), or ``None`` when none is verified."""
    from apps.authn.models import ContactEmail

    verified = ContactEmail.objects.filter(member=member, verified=True)
    contact = verified.filter(email_type="primary").first() or verified.order_by("created_at").first()
    return contact.email_address if contact else None
