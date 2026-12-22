"""Where each registration's ticket email stands, for ``get_ticket_email_status`` and the checks before a send.

The latest ``event.ticket_email`` job of a registration (the public registration's or one MCP queued) is its state
while it is newer than the last successful send: queued, sending, sent, failed, uncertain or cancelled. Otherwise the
registration's own record says sent, failed or not sent. A registration without an email address is skipped. Uncertain
is never counted as failed (R2-F-08): the provider may have taken the email, so it may have reached the person."""

from uuid import UUID

from apps.core.models import BackgroundJob
from apps.core.services.background_jobs import jobs_enabled
from apps.core.services.delivery_rates import Family, inline_batch_limit
from apps.event.services.ticket.jobs import ticket_delivery_revision
from apps.event.services.ticket.message import ticket_recipients

from ..core import ToolError
from ..core.admin_request import require_permission
from ..sheets.common import public_error
from .common import revision

KIND = "event.ticket_email"
STATUS_TOOL = "get_ticket_email_status"
# Registrations one status call takes: enough for a send at the usual email rates, and a result well under the
# 60,000-character cap (a send is held to inline_batch_limit, below).
MAX_REGISTRATIONS = 100
JOB_STATES = {
    BackgroundJob.Status.PENDING: "queued",
    BackgroundJob.Status.RETRY: "queued",
    BackgroundJob.Status.PROCESSING: "sending",
    BackgroundJob.Status.SUCCEEDED: "sent",
    BackgroundJob.Status.FAILED: "failed",
    BackgroundJob.Status.UNCERTAIN: "uncertain",
    BackgroundJob.Status.CANCELLED: "cancelled",
}
# States a send never takes: the email is on its way, may have reached the person, or has nowhere to go.
HELD = {
    "queued": "its ticket email is already queued",
    "sending": "its ticket email is being sent now",
    "uncertain": "its last ticket email may have reached the person: review it in I2G Admin before any resend",
    "skipped": "it has no email address (a phone-only registrant)",
}
UNCERTAIN_NOTE = "uncertain = may have reached the person; review in I2G Admin before any resend."


def registration_ids(value) -> list[UUID]:
    if not isinstance(value, list) or not value:
        raise ToolError("Give 'registration_ids': a list of registration ids.")
    if len(value) > MAX_REGISTRATIONS:
        raise ToolError(f"Give at most {MAX_REGISTRATIONS} registration ids per call.")
    try:
        ids = [UUID(str(item)) for item in value]
    except ValueError as exc:
        raise ToolError("Every registration id must be a UUID.") from exc
    if len(set(ids)) != len(ids):
        raise ToolError("Give each registration id once.")
    return ids


def load(model_admin, request, ids: list[UUID], permission: str) -> list:
    """The registrations, in the order given, once the owner may ``permission`` each in I2G Admin."""
    found = model_admin.get_queryset(request).filter(pk__in=ids).select_related("event", "ticket", "member")
    by_pk = {registration.pk: registration for registration in found}
    missing = [str(pk) for pk in ids if pk not in by_pk]
    if missing:
        raise ToolError("Registration not found or unavailable: " + ", ".join(missing))
    for registration in by_pk.values():
        require_permission(model_admin, request, "view", registration)
        if permission != "view":
            require_permission(model_admin, request, permission, registration)
    return [by_pk[pk] for pk in ids]


def latest_jobs(registrations, *, lock=False) -> dict[str, BackgroundJob]:
    ids = [str(registration.pk) for registration in registrations]
    jobs = BackgroundJob.objects.filter(kind=KIND, payload__registration_id__in=ids).order_by("created_at", "pk")
    return {job.payload["registration_id"]: job for job in (jobs.select_for_update() if lock else jobs)}


def state(registration, recipients, job) -> str:
    if not recipients:
        return "skipped"
    sent_at = registration.ticket_email_sent_at
    if job is not None and (sent_at is None or job.created_at > sent_at):
        return JOB_STATES.get(job.status, job.status)
    if sent_at:
        return "sent"
    return "failed" if registration.ticket_email_error else "not_sent"


def rows(registrations, jobs) -> list[dict]:
    result = []
    for registration in registrations:
        recipients = ticket_recipients(registration)
        job = jobs.get(str(registration.pk))
        result.append(
            {
                "registration_id": str(registration.pk),
                "ticket_code": registration.ticket_code,
                "attendee_name": registration.attendee_name,
                "event": registration.event.name,
                "state": state(registration, recipients, job),
                "email_addresses": len(recipients),
                "last_sent_at": registration.ticket_email_sent_at,
                "last_error": public_error(registration.ticket_email_error),
                "latest_job": {"status": job.status, "queued_at": job.created_at} if job else None,
                "_delivery_revision": ticket_delivery_revision(registration),
            }
        )
    return result


def public(row: dict) -> dict:
    return {key: value for key, value in row.items() if not key.startswith("_")}


def send_revision(ctx, sendable: list[dict]) -> str:
    """A version of what a send would do: each registration's addresses, last send and latest job."""
    state_ = [
        (row["registration_id"], row["_delivery_revision"], row["last_sent_at"], row["latest_job"]) for row in sendable
    ]
    return revision(ctx, {"kind": KIND, "registrations": sorted(state_, key=lambda item: item[0])})


def blocked(count: int) -> str | None:
    """Why ``count`` ticket emails cannot be queued now, or None."""
    if not jobs_enabled():
        return "Background jobs must be enabled to queue ticket emails."
    if count == 0:
        return "None of these registrations can be sent a ticket email over MCP now (see each one's state)."
    limit = inline_batch_limit(Family.EMAIL)
    if limit is None:
        return "No email channel is active, so nothing would be sent. Check Mail -> Delivery Rates in I2G Admin."
    if count > limit:
        return (
            f"{count} ticket emails are more than one request may send at the email channel's current rate (limit "
            f"{limit}; Mail -> Delivery Rates in I2G Admin). Ask for fewer registrations."
        )
    return None
