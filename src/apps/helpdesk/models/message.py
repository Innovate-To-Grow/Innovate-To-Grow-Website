"""A ticket's messages (customer mail, automated mail, internal notes, replies sent to the requester) and attachments.

A reply (``Kind.REPLY``, ServiceNow's "additional comments") is written by staff on the ticket page, or is the
automatic acknowledgement of a new ticket (``automatic``), and is sent by the background job ``helpdesk.send_reply``
(``services.outbound``): ``delivery_status`` follows it from queued to sent, failed or not confirmed. A note (``Kind.NOTE``, the
"work notes") is never sent.

Bodies are stored in PostgreSQL: the text as received (scrubbed of personal sign-in links) and the HTML sanitized on
the way in, shown only inside a sandboxed iframe. The raw MIME is never kept: the mailbox still holds the original.
Attachments are stored in the database too (``content``), except blocked file types, files over the size cap, and
anything of a message cut off at the read limit, which keep only their metadata and the reason.
"""

from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime

from django.conf import settings
from django.db import models

from apps.core.models import ProjectControlModel

from .ticket import Ticket

# A time zone's offset is under a day, so a time at least a day inside the calendar converts to every zone.
_EARLIEST = datetime.min.replace(tzinfo=UTC) + timedelta(days=1)
_LATEST = datetime.max.replace(tzinfo=UTC) - timedelta(days=1)


def representable_time(value: datetime | None) -> datetime | None:
    """``value`` (a naive one read as UTC) when every time zone can show it, else None.

    A sender's Date header can name an instant past the end of the calendar: 'Fri, 31 Dec 9999 23:59:59 -1400' is in
    year 10000 in UTC. Showing it in the site's time zone raises OverflowError, and PostgreSQL stores it but it can
    never be read back (the row then breaks every page that loads it), so such a date is dropped and the header text
    is shown as written instead.
    """
    if value is None:
        return None
    aware = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    try:
        instant = aware.astimezone(UTC)
    except OverflowError:
        return None
    return aware if _EARLIEST <= instant <= _LATEST else None


class TicketMessage(ProjectControlModel):
    class Kind(models.TextChoices):
        CUSTOMER = "customer", "Customer message"
        AUTOMATED = "automated", "Automated message"
        NOTE = "note", "Internal note"
        REPLY = "reply", "Reply to requester"

    class Delivery(models.TextChoices):
        NONE = "", "—"
        QUEUED = "queued", "Queued"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        # The mail service did not confirm it: it may or may not have arrived (never sent again by itself).
        UNCERTAIN = "uncertain", "Not confirmed"

    INBOUND_KINDS = (Kind.CUSTOMER, Kind.AUTOMATED)
    SCAM_REASON = "scam: "

    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="messages")
    kind = models.CharField(max_length=12, choices=Kind.choices, db_index=True)
    inbound = models.ForeignKey(
        "core.InboundMessage", null=True, blank=True, on_delete=models.SET_NULL, related_name="helpdesk_messages"
    )
    internet_message_id = models.CharField(max_length=255, blank=True, default="", db_index=True)
    in_reply_to = models.CharField(max_length=255, blank=True, default="")
    references = models.JSONField(default=list, blank=True)
    conversation_id = models.CharField(max_length=255, blank=True, default="", db_index=True)
    fingerprint = models.CharField(
        max_length=64,
        blank=True,
        default="",
        db_index=True,
        help_text="SHA-256 of the Message-ID (or of sender, date, subject and text without one): one copy per message.",
    )
    from_address = models.CharField(max_length=254, blank=True, default="")
    from_name = models.CharField(max_length=255, blank=True, default="")
    to_addresses = models.JSONField(default=list, blank=True)
    cc_addresses = models.JSONField(default=list, blank=True)
    reply_to = models.CharField(max_length=254, blank=True, default="")
    # Whom an inbound message speaks for when not its sender (a web form's Reply-To, a mailing list's poster), and the
    # mailing list it came through: a list is never a requester (``services.ingest.routing.people``).
    on_behalf_of = models.CharField(max_length=254, blank=True, default="", db_default="")
    on_behalf_name = models.CharField(max_length=255, blank=True, default="", db_default="")
    list_address = models.CharField(max_length=254, blank=True, default="", db_default="")
    subject = models.CharField(max_length=255, blank=True, default="")
    occurred_at = models.DateTimeField(
        db_index=True, help_text="When the mailbox received it (notes: when written); the Date header is not trusted."
    )
    sent_at = models.DateTimeField(null=True, blank=True, help_text="The message's own Date header, as claimed.")
    body_text = models.TextField(blank=True, default="")
    body_html = models.TextField(blank=True, default="", help_text="Sanitized on the way in.")
    body_truncated = models.BooleanField(default=False)
    body_purged_at = models.DateTimeField(null=True, blank=True)
    attached_messages = models.JSONField(
        default=list, blank=True, help_text="Forwarded or returned messages inside this one (headers, scrubbed text)."
    )
    auth_summary = models.JSONField(default=dict, blank=True, help_text="SPF / DKIM / DMARC results and the SCL.")
    scam_level = models.CharField(max_length=8, blank=True, default="")
    classification = models.CharField(max_length=16, blank=True, default="")
    subtype = models.CharField(max_length=32, blank=True, default="")
    signals = models.JSONField(default=list, blank=True)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="helpdesk_notes"
    )
    automatic = models.BooleanField(
        default=False, db_default=False, help_text="Sent by the helpdesk itself (the acknowledgement of a new ticket)."
    )
    delivery_status = models.CharField(
        max_length=12, choices=Delivery.choices, blank=True, default="", db_default="", db_index=True
    )
    delivery_error = models.CharField(max_length=255, blank=True, default="", db_default="")
    delivered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["occurred_at", "created_at"]
        verbose_name = "Ticket Message"
        verbose_name_plural = "Ticket Messages"

    def __str__(self):
        return f"{self.get_kind_display()} on {self.ticket_id}"

    @property
    def attached_list(self) -> list[dict]:
        """The attached messages to show, each with its Date header read as a time (``sent``, shown like every other
        time on the page), or None when it cannot be read (then the header is shown as written)."""
        shown = []
        for item in self.attached_messages or []:
            try:
                sent = parsedate_to_datetime(str(item.get("date") or "")) if item.get("date") else None
            except (TypeError, ValueError, IndexError, OverflowError):
                sent = None
            shown.append({**item, "sent": representable_time(sent)})
        return shown

    @property
    def scam_reasons(self) -> list[str]:
        """Why the scam checks warned about it (kept among its signals), shown to staff."""
        return [
            str(item)[len(self.SCAM_REASON) :] for item in self.signals or [] if str(item).startswith(self.SCAM_REASON)
        ]


class TicketAttachment(ProjectControlModel):
    message = models.ForeignKey(TicketMessage, on_delete=models.CASCADE, related_name="attachments")
    filename = models.CharField(max_length=255)
    declared_type = models.CharField(max_length=127, blank=True, default="")
    detected_type = models.CharField(max_length=127, blank=True, default="", help_text="Sniffed from the content.")
    size = models.PositiveBigIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True, default="")
    is_inline = models.BooleanField(default=False)
    content_id = models.CharField(max_length=255, blank=True, default="")
    blocked = models.BooleanField(default=False, help_text="A dangerous file type: only its metadata is kept.")
    not_stored_reason = models.CharField(max_length=255, blank=True, default="")
    content = models.BinaryField(null=True, blank=True, editable=False)
    purged_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = "Ticket Attachment"
        verbose_name_plural = "Ticket Attachments"

    def __str__(self):
        return self.filename

    @property
    def stored(self) -> bool:
        return self.content is not None
