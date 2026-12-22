"""One check-in per registration across stations, including concurrent scans."""

from django.db import IntegrityError

from apps.event.models import CheckInRecord, EventRegistration


def find_registration(check_in, ticket_code):
    return (
        EventRegistration.objects.filter(ticket_code=ticket_code, event=check_in.event).select_related("ticket").first()
    )


def record_scan(check_in, registration, actor):
    if not check_in.is_active or registration.event_id != check_in.event_id:
        raise ValueError("The check-in station is inactive or belongs to another event.")
    records = CheckInRecord.objects.select_related(
        "check_in",
        "check_in__event",
        "registration",
        "registration__ticket",
        "scanned_by",
    )
    try:
        record, created = records.get_or_create(
            registration=registration,
            defaults={"check_in": check_in, "scanned_by": actor},
        )
    except IntegrityError:
        existing = CheckInRecord.objects.filter(registration=registration).first()
        if existing:
            return existing, False
        raise
    return (records.get(pk=record.pk) if created else record), created
