from .manual_lines import is_single_address, split_manual_entries


def registrations_to_recipients(registrations):
    seen = set()
    recipients = []
    for registration in registrations:
        email = registration.attendee_email or registration.member.get_primary_email()
        if not email or email in seen:
            continue
        seen.add(email)
        first = registration.attendee_first_name or registration.member.first_name or ""
        last = registration.attendee_last_name or registration.member.last_name or ""
        recipients.append(
            {
                "member_id": registration.member_id,
                "email": email,
                "first_name": first,
                "last_name": last,
                "full_name": f"{first} {last}".strip(),
            }
        )
    return recipients


def members_to_recipients(members, *, send_all=False, subscribed_only=False):
    """One recipient per address of each member: the primary only, or every address with ``send_all``.

    ``subscribed_only`` keeps just the addresses whose own ``subscribe`` flag is on (the "subscribers" audience).
    """
    seen = set()
    recipients = []
    for member in members:
        if subscribed_only:
            emails = _subscribed_member_emails(member, send_all=send_all)
        else:
            emails = _member_emails(member, send_all=send_all)
        for email in emails:
            if not email or email in seen:
                continue
            seen.add(email)
            recipients.append(
                {
                    "member_id": member.id,
                    "email": email,
                    "first_name": member.first_name or "",
                    "last_name": member.last_name or "",
                    "full_name": member.get_full_name(),
                }
            )
    return recipients


def manual_emails_from_body(body: str):
    """One recipient per typed address (several per line are split), as typed; invalid entries are skipped; repeats differing only in case are dropped (first spelling kept).

    No member is attached here: ``resolvers._manual`` matches the addresses to member accounts.
    """
    recipients = []
    seen = set()
    for email in split_manual_entries(body):
        # Anything that is not exactly one address is never queued: it could not be matched against suppression.
        if not is_single_address(email) or email.lower() in seen:
            continue
        seen.add(email.lower())
        recipients.append(
            {
                "member_id": None,
                "email": email,
                "first_name": "",
                "last_name": "",
                "full_name": "",
            }
        )
    return recipients


def _member_emails(member, *, send_all: bool):
    if send_all:
        return [
            contact_email.email_address for contact_email in member.contact_emails.all() if contact_email.email_address
        ]
    primary = member.get_primary_email()
    return [primary] if primary else []


def _subscribed_member_emails(member, *, send_all: bool):
    # Reads the contact_emails prefetch directly: Member.get_primary_email() falls back to a query that ignores
    # the subscribe flag, so it would return an unsubscribed primary.
    return [
        contact_email.email_address
        for contact_email in member.contact_emails.all()
        if contact_email.email_address
        and contact_email.subscribe
        and (send_all or contact_email.email_type == "primary")
    ]
