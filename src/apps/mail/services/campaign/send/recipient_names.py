"""The names a campaign recipient's message is personalized with, kept on its recipient log.

The audience row carries them (for an event audience, the registration's attendee name), so a log stores them when
it is created and a queued or resumed send personalizes from the log, exactly as the in-process send does from the
row. A log created before the names were stored has both blank: it falls back to its member's account name.
"""

from apps.mail.models import RecipientLog

NAME_MAX_LENGTH = 150  # RecipientLog / SmsRecipientLog ``first_name`` and ``last_name``


def log_names(recipient: dict) -> dict:
    """The ``first_name`` / ``last_name`` values a recipient log stores for an audience row."""
    return {
        "first_name": (recipient.get("first_name") or "")[:NAME_MAX_LENGTH],
        "last_name": (recipient.get("last_name") or "")[:NAME_MAX_LENGTH],
    }


def names_from_log(log) -> dict:
    """The names stored on ``log``; for an old log without them, its member's account name."""
    if log.first_name or log.last_name:
        return {"first_name": log.first_name, "last_name": log.last_name}
    member = log.member
    return {
        "first_name": getattr(member, "first_name", "") or "",
        "last_name": getattr(member, "last_name", "") or "",
    }


def new_email_log(campaign, recipient: dict) -> RecipientLog:
    """An unsaved first-attempt log for an in-process send to ``recipient`` (an audience row)."""
    return RecipientLog(
        campaign=campaign,
        member_id=recipient["member_id"],
        email_address=recipient["email"],
        recipient_name=recipient["full_name"],
        **log_names(recipient),
        attempts=1,
    )
