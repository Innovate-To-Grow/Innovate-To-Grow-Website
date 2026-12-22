"""D-3: ticket emails over MCP, queued as background jobs (``event.ticket_email``, the job a public registration
already queues) instead of sent inside the call. ``get_ticket_email_status`` reports where each registration's
ticket email stands (``ticket_state``); ``send_ticket_emails`` queues the ticket email again for the registrations
the status offers: full access with the delivery opt-in, once an Admin approved the exact call, and never more than
I2G Admin's resend sends from one request (``inline_batch_limit``). Send All Tickets stays in I2G Admin."""

from collections import Counter

from django.urls import reverse

from apps.core.services.background_jobs import enqueue_job
from apps.event.models import EventRegistration
from apps.mcp_server.models import McpJobLink

from ..core import APPROVAL_NOTE, FULL, Tool, ToolError, register
from ..core.admin_request import build_admin_request, model_admin_for, require_permission
from ..jobs.links import link_job
from . import ticket_state
from .common import REVISION, check_fields, check_revision, require_jobs
from .ticket_state import HELD, KIND, STATUS_TOOL, UNCERTAIN_NOTE

SEND_FIELDS = {"registration_ids", "revision"}
IDS = {
    "type": "array",
    "items": {"type": "string", "format": "uuid"},
    "minItems": 1,
    "maxItems": ticket_state.MAX_REGISTRATIONS,
    "uniqueItems": True,
}


def _admin(ctx, permission: str):
    request = build_admin_request(ctx, method="GET" if permission == "view" else "POST")
    model_admin = model_admin_for(EventRegistration)
    require_permission(model_admin, request, permission)
    return model_admin, request


def ticket_email_status(ctx, arguments: dict) -> dict:
    check_fields(arguments, {"registration_ids"})
    ids = ticket_state.registration_ids(arguments["registration_ids"])
    model_admin, request = _admin(ctx, "view")
    registrations = ticket_state.load(model_admin, request, ids, "view")
    rows = ticket_state.rows(registrations, ticket_state.latest_jobs(registrations))
    ctx.count_rows(len(rows))
    result = {
        "registrations": [ticket_state.public(row) for row in rows],
        "counts": dict(Counter(row["state"] for row in rows)),
        "note": UNCERTAIN_NOTE,
    }
    if not (ctx.connection.allows(FULL) and ctx.connection.allow_delivery):
        return {**result, "blocked": "Reconnect with full access and the delivery opt-in to queue tickets."}
    if "resend_ticket_email" not in model_admin.get_actions(request) or not all(
        model_admin.has_change_permission(request, reg) for reg in registrations
    ):
        return {**result, "blocked": "This ticket resend action is not available in I2G Admin."}
    sendable = [row for row in rows if row["state"] not in HELD]
    reason = ticket_state.blocked(len(sendable))
    if reason:
        result["blocked"] = reason
        return result
    result["send_arguments"] = {
        "registration_ids": [row["registration_id"] for row in sendable],
        "revision": ticket_state.send_revision(ctx, sendable),
    }
    if len(sendable) < len(rows):
        result["left_out"] = {row["registration_id"]: HELD[row["state"]] for row in rows if row["state"] in HELD}
    return result


def _checked(ctx, arguments: dict, *, lock: bool):
    """The registrations of a send that may go ahead now, with their rows, as the status would offer them."""
    check_fields(arguments, SEND_FIELDS)
    require_jobs()
    ids = ticket_state.registration_ids(arguments["registration_ids"])
    model_admin, request = _admin(ctx, "change")
    if "resend_ticket_email" not in model_admin.get_actions(request):
        raise ToolError("This ticket resend action is not available in I2G Admin.")
    if lock:  # the base rows first: the admin's queryset may join nullable relations
        list(
            EventRegistration.objects.select_for_update().filter(pk__in=ids).order_by("pk").values_list("pk", flat=True)
        )
    registrations = ticket_state.load(model_admin, request, ids, "change")
    rows = ticket_state.rows(registrations, ticket_state.latest_jobs(registrations, lock=lock))
    held = [
        f"{row['ticket_code'] or row['registration_id']}: {HELD[row['state']]}" for row in rows if row["state"] in HELD
    ]
    if held:
        raise ToolError(f"Nothing was queued. {'; '.join(held)}. Run {STATUS_TOOL} again.")
    reason = ticket_state.blocked(len(rows))
    if reason:
        raise ToolError(f"Nothing was queued. {reason}")
    check_revision(arguments["revision"], ticket_state.send_revision(ctx, rows), STATUS_TOOL)
    return model_admin, request, registrations, rows


def preview_send(ctx, arguments: dict) -> dict:
    """The approval preview: whose ticket is emailed again, checked against the current state."""
    _model_admin, _request, _registrations, rows = _checked(ctx, arguments, lock=False)
    keys = ("registration_id", "ticket_code", "attendee_name", "event", "state", "email_addresses", "last_sent_at")
    return {
        "action": f"Email the ticket to {len(rows)} registration(s). Delivery cannot be undone.",
        "registrations": [{key: row[key] for key in keys} for row in rows],
        "review_in_admin": reverse("admin:event_eventregistration_changelist"),
    }


def send_ticket_emails(ctx, arguments: dict) -> dict:
    model_admin, request, registrations, rows = _checked(ctx, arguments, lock=True)
    queued = []
    for registration, row in zip(registrations, rows, strict=True):
        job, _created = enqueue_job(
            kind=KIND,
            dedupe_key=f"{registration.pk}:mcp:{ctx.call.pk}",
            payload={"registration_id": str(registration.pk), "delivery_revision": row["_delivery_revision"]},
            can_retry_after_claim=False,  # a lost claim may already have sent it: never sent twice
        )
        link_job(ctx, job, McpJobLink.Action.QUEUED)
        model_admin.log_change(request, registration, "Queued the ticket email over MCP.")
        queued.append({"registration_id": str(registration.pk), "job_id": str(job.pk)})
    ctx.note_side_effect(f"Queued {len(queued)} ticket email(s). Delivery cannot be undone.")
    return {"status": "queued", "total": len(queued), "jobs": queued, "next_step": f"Follow them with {STATUS_TOOL}."}


register(
    Tool(
        name=STATUS_TOOL,
        title="Check registrations' ticket emails",
        description=(
            "Where each registration's ticket email stands: sent, queued, sending, failed, uncertain (it may have "
            "reached the person: review it in I2G Admin before any resend), cancelled, not_sent, or skipped (no "
            "email address). When some can be emailed again, the result has send_arguments for send_ticket_emails. "
            "Nothing is sent."
        ),
        handler=ticket_email_status,
        input_schema={"properties": {"registration_ids": IDS}, "required": ["registration_ids"]},
    ),
    Tool(
        name="send_ticket_emails",
        title="Send or resend ticket emails",
        description=(
            "Queue the ticket email (the ticket, its barcode and sign-in link) for registrations, as I2G Admin's "
            "Resend ticket email does. Call with the send_arguments of get_ticket_email_status. Delivery cannot be "
            "undone. Sending to every registrant (Send All Tickets) stays in I2G Admin." + APPROVAL_NOTE
        ),
        approval_reason="Queues a ticket email to every registration in the preview; delivery cannot be undone.",
        access=FULL,
        requires_delivery=True,
        side_effects="Queues ticket emails for external delivery.",
        preview=preview_send,
        handler=send_ticket_emails,
        input_schema={"properties": {"registration_ids": IDS, "revision": REVISION}, "required": sorted(SEND_FIELDS)},
    ),
)
