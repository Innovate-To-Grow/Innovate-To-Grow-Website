"""Review and send tickets to the same recipients as I2G Admin, after the registration has committed."""

from functools import partial

from django.db import transaction

from apps.event.models import Event
from apps.event.services.ticket.message import split_ticket_recipients

from ...tools.admin.bridge.lookup import load_object
from ...tools.admin.related.selection import selected_rows
from ...tools.core import ToolError
from ...tools.core.admin_request import model_admin_for, require_permission
from ...tools.core.approvals import APPROVER_NOTE
from ...tools.delivery import ticket_state
from ..framework.registry import PK, PKS, VALUES, Plan, register_operation
from .forms import DELIVERY, form_plan


def _review(inv, rows):
    """The connection owner's approval page can show the exact recipient list without copying it into logs."""
    existing = [row for row in rows if not row._state.adding]
    latest = ticket_state.latest_jobs(existing, lock=True)
    for row in ticket_state.rows(existing, latest):
        if row["state"] in {"queued", "sending", "uncertain"}:
            raise ToolError(f"Cannot send this ticket: {ticket_state.HELD[row['state']]}.")
    recipients = [split_ticket_recipients(row) for row in rows]
    inv.ctx.bind_rows(
        [*(row.event for row in rows), *(row.ticket for row in rows if row.ticket_id)],
        recipients=recipients,
    )
    linked = [email for addresses, _ in recipients for email in addresses]
    plain = [email for _, addresses in recipients for email in addresses]
    return {
        "addresses_with_sign_in": len(linked),
        "addresses_without_sign_in": len(plain),
        APPROVER_NOTE: f"With sign-in link: {', '.join(linked) or 'none'}. Ticket only: {', '.join(plain) or 'none'}.",
    }


@register_operation(
    "tickets.send",
    "Review and finish the registration page’s immediate ticket send in I2G Admin. Use send_ticket_emails to queue.",
    "event.EventRegistration",
    fields={"event_id": PK, "pks": PKS},
    optional=("event_id", "pks"),
    actions=("resend_ticket_email",),
    routes=("event_eventregistration_send_all_ticket_emails",),
    opt_ins=DELIVERY,
)
def tickets(inv):
    ma, request, params = inv.ma, inv.request, inv.params
    if len(params) != 1:
        raise ToolError("Choose either event_id for all tickets or pks for selected registrations.")
    event = None
    if "event_id" in params:
        event = load_object(model_admin_for(Event), request, params["event_id"])
        qs = ma.get_queryset(request).filter(event=event).order_by("created_at")
    else:
        if "resend_ticket_email" not in ma.get_actions(request):
            raise ToolError("This action is not available.")
        _, qs = selected_rows(ma, request, params["pks"])
    rows = list(qs.select_related("event", "ticket", "member").select_for_update(of=("self",)))
    if not rows or not ma._inline_batch_allowed(request, len(rows)):
        raise ToolError("No registrations or too many for the current delivery rate. Select a smaller batch.")
    for row in rows:
        require_permission(ma, request, "view", row)
        require_permission(ma, request, "change", row)
    inv.ctx.bind_rows(rows)

    def commit():
        if event and not ma._claim_send_all(request, event):
            raise ToolError("Ticket emails for this event were just sent.")
        transaction.on_commit(partial(ma._send_ticket_email_rows, request, rows), robust=True)
        return {"scheduled_after_commit": len(rows), "next_step": "Check ticket_email_sent_at and ticket_email_error."}

    return Plan(
        {
            "event": event.name if event else None,
            "total": len(rows),
            **_review(inv, rows),
            "previously_sent": sum(bool(r.ticket_email_sent_at) for r in rows),
        },
        commit,
    )


@register_operation(
    "tickets.create_and_send",
    "Register an attendee and send their ticket after saving.",
    "event.EventRegistration",
    fields={"values": VALUES},
    permission="add",
    opt_ins=DELIVERY,
)
@register_operation(
    "tickets.save_and_send",
    "Save the selected ticket and send its email after commit.",
    "event.EventRegistration",
    fields={"pk": PK, "values": VALUES},
    opt_ins=DELIVERY,
)
def ticket_form(inv):
    def review(registration):
        registration.populate_attendee()
        return {"event": registration.event.name, "ticket": registration.ticket.name, **_review(inv, [registration])}

    return form_plan(inv, inv.params["values"], extra={"_send_ticket_email": "1"}, review=review)
