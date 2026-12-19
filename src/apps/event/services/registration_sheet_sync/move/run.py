"""Moving a synced registration table on its worksheet: the review (read only) and the backed-up move itself."""

from django.db import transaction

from apps.event.models import Event, RegistrationSheetSyncConfig

from ..sync.prepare import INSPECTION_TIMEOUT, _config_for, _prepare
from ..worksheet.sheets import RegistrationSyncConflict, RegistrationSyncError, service_account_email
from ..worksheet.snapshot import backup_worksheet, read_snapshot, spreadsheet_for
from .plan import plan_table_move
from .requests import move_requests

_STALE = "The worksheet or its registrations changed since the review. Review the move again."
_NOTHING_TO_MOVE = "This tab has no synced table to move. Place the table and save the settings instead."


def review_table_move(event, *, to_row, to_column, config=None):
    """What moving the table to (``to_row``, ``to_column``) would do, read only: the summary and the plan
    fingerprint a confirmation must still match."""
    config = config or _config_for(event)
    try:
        _, snapshot, plan, _ = _prepare(event, config, timeout=INSPECTION_TIMEOUT)
    except RegistrationSyncError:
        raise
    except Exception as exc:
        raise RegistrationSyncError(f"Unable to inspect registration worksheet: {exc}") from exc
    move = plan_table_move(snapshot, plan, config.header_row, to_row, to_column)
    if move is None:
        raise RegistrationSyncError(_NOTHING_TO_MOVE)
    return {**move.summary(), "fingerprint": plan.fingerprint}


def move_registration_table(event, *, to_row, to_column, expected_fingerprint):
    """Back up the worksheet, then move the synced table to (``to_row``, ``to_column``) and point the header row
    setting at it, all while holding the event and destination locks a sync takes. Returns the new range."""
    with transaction.atomic():
        event = Event.objects.select_for_update(no_key=True).get(pk=event.pk)
        config = _config_for(event)
        worksheet, snapshot, plan, credentials = _prepare(event, config, lock=True)
        if plan.fingerprint != expected_fingerprint:
            raise RegistrationSyncConflict(_STALE)
        move = plan_table_move(snapshot, plan, config.header_row, to_row, to_column)
        if move is None:
            raise RegistrationSyncConflict(_NOTHING_TO_MOVE)
        if move.blockers:
            raise RegistrationSyncConflict(" ".join(move.blockers))
        requests = move_requests(
            snapshot, plan, move, event_id=event.pk, editor_email=service_account_email(credentials)
        )
        if read_snapshot(worksheet).fingerprint() != snapshot.fingerprint():
            raise RegistrationSyncConflict(_STALE)
        backup_worksheet(worksheet)
        try:
            spreadsheet_for(worksheet).batch_update({"requests": requests})
        except Exception as exc:
            raise RegistrationSyncError(f"Google Sheets refused the move; nothing was moved: {exc}") from exc
        # Mappings apply only before the first sync; the table's columns now live in the moved metadata.
        RegistrationSheetSyncConfig.objects.filter(event=event).update(header_row=to_row, column_mappings={})
    return move.target
