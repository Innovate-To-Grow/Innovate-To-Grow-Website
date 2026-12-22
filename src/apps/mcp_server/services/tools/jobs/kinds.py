"""The background job kinds MCP manages, and what each needs before a client may see or retry one of its jobs.

Only Google Sheet syncs are listed: each run rewrites the sheet from the database, so a second run cannot duplicate
anything. Every other kind is refused, email and SMS deliveries above all (a retry of an uncertain delivery may send
the message twice). A retry also needs the opt-ins the tool that queues such a job needs, holds the lock the tools
that queue such a job take, and is bound to where the job writes (its destination fingerprint).
"""

from uuid import UUID

from apps.authn.models import MemberSheetSyncConfig
from apps.authn.services.members.sheet_sync.scheduler import MEMBER_SHEET_JOB_KIND
from apps.core.models import BackgroundJob
from apps.event.admin.registration_sheet.form import configuration_fingerprint
from apps.event.models import Event, RegistrationSheetSyncConfig
from apps.event.services.registration_sheet_sync.schedule.state import JOB_KIND as REGISTRATION_SHEET_JOB_KIND

from .describe import ACTIVE

DELIVERY_KIND_PARTS = ("email", "sms", "campaign", "ticket", "notification")
RegistrationState = RegistrationSheetSyncConfig.State


class MemberSheetKind:
    label = "Member Google Sheet sync"
    opt_ins = ("allow_sheet_sync",)

    def target(self, job):
        """``(model, row)`` whose I2G Admin permission governs the job (row may be None: model-level)."""
        return MemberSheetSyncConfig, MemberSheetSyncConfig.objects.filter(is_enabled=True).first()

    def lock(self, job, row) -> None:
        """The lock sync_member_sheet takes, so two requests for the sheet never both see no queued job."""
        MemberSheetSyncConfig.objects.select_for_update().filter(is_enabled=True).first()

    def destination(self, job, row) -> list:
        """Where the job writes (only asked once ``blocked`` passed, so ``row`` exists)."""
        return [str(row.pk), row.google_sheet_id, row.worksheet_gid]

    def duplicates(self, job):
        return BackgroundJob.objects.filter(kind=job.kind, status__in=ACTIVE).exclude(pk=job.pk)

    def blocked(self, job, row) -> str:
        if row is None or not row.is_configured:
            return "Member sheet sync is no longer enabled or has no sheet; an Admin configures it in I2G Admin."
        return ""


class RegistrationSheetKind:
    label = "Event registration Google Sheet sync"
    opt_ins = ("allow_sheet_sync", "allow_delivery")

    def target(self, job):
        event_id = _event_id(job)
        return Event, Event.objects.filter(pk=event_id).first() if event_id else None

    def lock(self, job, row) -> None:
        if row is not None:
            RegistrationSheetSyncConfig.objects.select_for_update().filter(event=row).first()

    def destination(self, job, row) -> list:
        config = RegistrationSheetSyncConfig.objects.filter(event=row).first()
        settings = configuration_fingerprint(row, config) if config is not None else None
        return [str(row.pk), row.registration_sheet_id, row.registration_sheet_gid, settings]

    def duplicates(self, job):
        event_id = _event_id(job)
        active = BackgroundJob.objects.filter(kind=job.kind, status__in=ACTIVE).exclude(pk=job.pk)
        return active.filter(payload__event_id=str(event_id))

    def blocked(self, job, row) -> str:
        if row is None:
            return "The job's event no longer exists."
        if not row.registration_sheet_id:
            return "The event no longer has a registration sheet."
        state = RegistrationSheetSyncConfig.objects.filter(event=row).values_list("state", flat=True).first()
        if state == RegistrationState.BLOCKED:
            return "The event's sheet sync is blocked by a conflict; resolve it in I2G Admin first."
        if state == RegistrationState.RUNNING:
            return "The event's sheet sync is running now; check again once it finishes."
        return ""


def _event_id(job) -> UUID | None:
    try:
        return UUID(str((job.payload or {}).get("event_id")))
    except ValueError:
        return None


def latest_registration_job(event):
    """``event``'s newest registration sheet sync job (any status), or None."""
    jobs = BackgroundJob.objects.filter(kind=REGISTRATION_SHEET_JOB_KIND, payload__event_id=str(event.pk))
    return jobs.order_by("-created_at").first()


KINDS = {MEMBER_SHEET_JOB_KIND: MemberSheetKind(), REGISTRATION_SHEET_JOB_KIND: RegistrationSheetKind()}


def refusal(kind: str) -> str:
    """Why a job of an unlisted kind is never retried over MCP."""
    if any(part in kind for part in DELIVERY_KIND_PARTS):
        return (
            "This job delivers email or SMS. A failed or uncertain delivery may already have reached people, so it "
            "is never retried over MCP; review it in I2G Admin (Background jobs)."
        )
    return "Only Google Sheet sync jobs can be retried over MCP; review this job in I2G Admin (Background jobs)."
