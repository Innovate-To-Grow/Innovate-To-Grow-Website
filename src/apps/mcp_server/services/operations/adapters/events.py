"""Check-in scanning and winners display use the same validation and persistence as Admin."""

from copy import copy

from django.db import IntegrityError

from apps.event.admin.schedule.winners_display import _preview_answer
from apps.event.models import CheckInRecord, EventRegistration
from apps.event.services.registration.checkin import find_registration, record_scan
from apps.event.views.checkin.payloads import attendee_payload, parse_ticket_code

from ...tools.admin.bridge.lookup import load_object
from ...tools.content.winners import winners_form
from ...tools.content.winners_input import UPDATE_SCHEMA
from ...tools.core import ToolError
from ...tools.core.admin_request import model_admin_for
from ..framework.registry import PK, TEXT, Plan, register_operation


@register_operation(
    "checkin.scan",
    "Check in one attendee at an active station.",
    "event.CheckIn",
    permission="view",
    fields={"pk": PK, "barcode": TEXT},
    routes=("event_checkin_scanner",),
)
def scan(inv):
    station = inv.obj
    if not station.is_active:
        raise ToolError("This check-in session is not active.")
    reg = find_registration(station, parse_ticket_code(inv.params["barcode"]))
    if not reg:
        raise ToolError("No matching registration at this event.")
    reg = load_object(model_admin_for(EventRegistration), inv.request, reg.pk)
    existing = CheckInRecord.objects.filter(registration=reg).first()
    inv.ctx.bind_rows([station, reg, *([existing] if existing else [])])

    def commit():
        try:
            record, created = record_scan(station, reg, inv.ctx.user)
        except IntegrityError as exc:
            raise ToolError("Could not finalize check-in. Please try again.") from exc
        return {
            "status": "success" if created else "duplicate",
            "record_id": str(record.pk),
            "station": str(record.check_in_id),
            "scanned_at": record.created_at,
            "scan_count": CheckInRecord.objects.filter(registration__event=station.event).count(),
            "station_scan_count": station.records.count(),
        }

    return Plan({"station": station.name, "attendee": attendee_payload(reg), "duplicate": bool(existing)}, commit)


DISPLAY_FIELDS = {name: value for name, value in UPDATE_SCHEMA["properties"].items() if name != "schedule_id"}


@register_operation(
    "schedule.winners_preview",
    "Preview the winners display and unsaved edits without publishing. Save using update_winners_display.",
    "event.CurrentProjectSchedule",
    fields={"pk": PK, **DISPLAY_FIELDS},
    optional=tuple(DISPLAY_FIELDS),
    routes=("event_currentprojectschedule_winners_display_preview",),
    read=True,
)
def winners(inv):
    changes = {name: value for name, value in inv.params.items() if name in DISPLAY_FIELDS}
    form = winners_form(inv.obj, changes)
    draft = copy(inv.obj)
    form.apply(draft)
    inv.ctx.count_rows(1)
    return Plan({"show_winners": draft.show_winners, **_preview_answer(draft)})
