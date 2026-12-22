"""Reading the destination and planning a sync, without writing: shared by every sync, and the inspection view."""

from django.db.models import Prefetch, prefetch_related_objects

from apps.event.models import (
    EventRegistration,
    Question,
    RegistrationSheetSyncConfig,
    RegistrationSheetSyncRecord,
)

from ..plan.planner import plan_sync
from ..plan.schema import registration_fields, registration_values
from ..preview.canvas import sheet_canvas
from ..preview.layout import sheet_layout
from ..preview.letters import column_letter
from ..preview.tabs import spreadsheet_tabs
from ..worksheet.sheets import RegistrationSyncConflict, RegistrationSyncError
from ..worksheet.snapshot import lock_destination, read_snapshot

# Seconds each Google request of an inspection may take: to connect, and to wait for the answer. An inspection serves
# an admin page (Check connection, Preview changes, the live preview), so a hung Google call fails it instead of
# holding a server request slot. Sync runs keep gspread's default and wait.
INSPECTION_TIMEOUT = (5, 20)


def _config_for(event):
    return RegistrationSheetSyncConfig.objects.filter(event=event).first() or RegistrationSheetSyncConfig(event=event)


def _prepare(event, config, worksheet=None, *, lock=False, timeout=None):
    import apps.event.services.registration_sheet_sync as api

    if not event.registration_sheet_id:
        raise RegistrationSyncError("Registration Google Sheet ID is not configured.")
    config.full_clean()
    credentials = api.GoogleCredentialConfig.load()
    if not credentials.is_configured:
        raise RegistrationSyncError("No active Google service account is configured.")
    worksheet = worksheet or api._get_worksheet(event, timeout=timeout)
    if lock:
        lock_destination(getattr(worksheet, "spreadsheet_id", None) or event.registration_sheet_id, worksheet.id)
    snapshot = read_snapshot(worksheet)
    prefetch_related_objects([event], Prefetch("questions", queryset=Question.objects.order_by("order", "pk")))
    fields = registration_fields(event, config)
    registrations = list(
        EventRegistration.objects.filter(event=event).select_related("ticket").order_by("created_at", "pk")
    )
    values = {
        str(registration.pk): registration_values(registration, event, index + 1, fields)
        for index, registration in enumerate(registrations)
    }
    receipts = list(RegistrationSheetSyncRecord.objects.filter(event=event))
    known = {str(record.registration_id) for record in receipts if record.synced_at}
    deleted = {str(record.registration_id) for record in receipts if record.deleted_at}
    plan = plan_sync(
        snapshot,
        fields=fields,
        current_values=values,
        deleted_ids=deleted,
        known_ids=known,
        event_id=event.pk,
        config=config,
    )
    if plan.stale_rows:
        foreign = {
            str(identity)
            for identity in EventRegistration.objects.filter(
                pk__in=[stale["registration_id"] for stale in plan.stale_rows]
            ).values_list("pk", flat=True)
        }
        for stale in plan.stale_rows:
            if stale["registration_id"] in foreign:
                plan.conflicts.append(
                    f"Row {stale['row']} belongs to a registration from a different event. Choose a separate worksheet."
                )
    return worksheet, snapshot, plan, credentials


def inspect_registration_sheet(event, *, config=None, include_tabs=False):
    """Read provider/source state only; never create configuration, jobs or backups. ``include_tabs`` also lists the
    spreadsheet's tabs, at the cost of two more reads."""
    try:
        config = config or _config_for(event)
        worksheet, snapshot, plan, _ = _prepare(event, config, timeout=INSPECTION_TIMEOUT)
    except RegistrationSyncError:
        raise
    except Exception as exc:
        raise RegistrationSyncError(f"Unable to inspect registration worksheet: {exc}") from exc
    header = snapshot.values[config.header_row - 1] if len(snapshot.values) >= config.header_row else []
    fields = registration_fields(event, config)
    labels = {field.key: field.label for field in fields}
    return {
        "connection": {
            "sheet_id": event.registration_sheet_id,
            "worksheet_id": snapshot.sheet_id,
            "worksheet_title": snapshot.title,
            "header_row": config.header_row,
        },
        "columns": [{**column, "letter": column_letter(column["column"])} for column in plan.columns],
        "existing_columns": [
            {"column": index + 1, "letter": column_letter(index + 1), "label": label}
            for index, label in enumerate(header)
        ],
        "layout": sheet_layout(snapshot, plan, config.header_row, labels, config.column_mappings),
        "canvas": sheet_canvas(snapshot, plan, config.header_row, fields),
        "worksheets": (
            spreadsheet_tabs(worksheet, header_row=config.header_row, event_id=event.pk) if include_tabs else None
        ),
        "counts": plan.counts,
        "conflicts": plan.conflicts,
        "legacy_matches": plan.legacy_matches,
        "stale_rows": plan.stale_rows,
        "requires_adoption": plan.requires_adoption,
        "can_sync": not plan.conflicts and not plan.requires_adoption,
        "fingerprint": plan.fingerprint,
    }


def _verify_plan(plan, *, adopt_legacy=False, expected_fingerprint=None):
    if expected_fingerprint is not None and plan.fingerprint != expected_fingerprint:
        raise RegistrationSyncConflict(
            "The preview is no longer current. Preview the worksheet again before applying changes."
        )
    if plan.conflicts:
        raise RegistrationSyncConflict(" ".join(plan.conflicts))
    if plan.requires_adoption and not adopt_legacy:
        raise RegistrationSyncConflict(
            "Existing rows need reviewed legacy adoption before automatic sync can continue."
        )
    if plan.requires_adoption and not expected_fingerprint:
        raise RegistrationSyncConflict("Legacy adoption requires a current reviewed preview.")
