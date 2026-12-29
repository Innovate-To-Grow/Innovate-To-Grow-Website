"""How a member is described to the AI: identity, organization and contact details, never account secrets.

Member lists use the contact fields below. Single-record reads can also include the effective Admin role. The password hash, Admin and superuser flags, permissions, the base64
profile image and the self-service registration flags are left out on purpose: the AI needs to recognise and reach
a person, not to see or reason about their account security.
"""

from django.urls import reverse

from apps.core.utils.access import user_is_admin
from apps.mcp_server.services.oauth.urls import issuer


def admin_role(member) -> str:
    return "admin" if user_is_admin(member) else "member"


def serialize_email(contact) -> dict:
    return {
        "address": contact.email_address,
        "type": contact.email_type,
        "is_primary": contact.email_type == "primary",
        "verified": contact.verified,
        "subscribed": contact.subscribe,
    }


def serialize_phone(contact) -> dict:
    return {
        "number": contact.phone_number,
        "region": contact.region,
        "verified": contact.verified,
        "subscribed": contact.subscribe,
    }


def serialize_member(member) -> dict:
    """The member and their contact details (from the admin queryset's prefetch, so a list costs two queries)."""
    emails = sorted(
        member.contact_emails.all(), key=lambda contact: (contact.email_type != "primary", contact.created_at)
    )
    phones = sorted(member.contact_phones.all(), key=lambda contact: contact.created_at)
    return {
        "id": str(member.pk),
        "name": member.get_full_name(),
        "first_name": member.first_name,
        "middle_name": member.middle_name,
        "last_name": member.last_name,
        "organization": member.organization,
        "title": member.title,
        "is_active": member.is_active,
        "date_joined": member.date_joined,
        "emails": [serialize_email(contact) for contact in emails],
        "phones": [serialize_phone(contact) for contact in phones],
        "admin_url": issuer() + reverse("admin:authn_member_change", args=[member.pk]),
    }
