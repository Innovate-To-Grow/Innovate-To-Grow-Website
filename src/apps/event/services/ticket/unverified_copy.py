"""The ticket for a secondary address nobody verified: the same ticket, without the one-tap sign-in link."""

import logging

from apps.core.services.email import email_tracking

from .message import _build_ticket_message, ticket_page_url

logger = logging.getLogger(__name__)


def send_unverified_copy(registration, *, config, recipients, send) -> None:
    """Send the copy once, best effort, after the ticket itself was accepted and recorded.

    Its button opens the ticket's page, where the visitor signs in as usual. ``send`` is the ticket sender
    (``mail._send_via_ses``). A failure is logged: it never turns the delivered ticket into a failure or reruns it.
    """
    try:
        message = _build_ticket_message(
            registration, config=config, login_url=ticket_page_url(registration), recipients=recipients
        )
        with email_tracking(category="event_ticket", source_type="event.eventregistration", source_id=registration.pk):
            sent = send(config=config, mime_message=message)
    except Exception:  # noqa: BLE001 - the ticket was delivered and recorded; its copy cannot undo that.
        logger.exception("Ticket copy for the unverified secondary email of registration %s failed", registration.pk)
        return
    if not sent:
        logger.warning(
            "Ticket copy for the unverified secondary email of registration %s was not sent", registration.pk
        )
