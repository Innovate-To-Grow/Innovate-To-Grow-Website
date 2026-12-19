"""Moving a synced registration table on its worksheet, or reordering its columns: the reviews (read only) and the
backed-up changes themselves."""

from django.db import transaction

from apps.event.models import Event, RegistrationSheetSyncConfig

from ..plan.schema import registration_fields
from ..sync.prepare import INSPECTION_TIMEOUT, _config_for, _prepare
from ..worksheet.sheets import RegistrationSyncConflict, RegistrationSyncError, service_account_email
from ..worksheet.snapshot import backup_worksheet, read_snapshot, spreadsheet_for
from .plan import plan_table_move
from .reorder import plan_column_order, reorder_requests
from .requests import move_requests

_STALE = "The worksheet or its registrations changed since the review. Review the change again."
_NOTHING_TO_MOVE = "This tab has no synced table to move. Place the table and save the settings instead."


def _inspect(event, config):
    try:
        _, snapshot, plan, _ = _prepare(event, config, timeout=INSPECTION_TIMEOUT)
    except RegistrationSyncError:
        raise
    except Exception as exc:
        raise RegistrationSyncError(f"Unable to inspect registration worksheet: {exc}") from exc
    return snapshot, plan


def _change_locked(event, expected_fingerprint, build):
    """Under the event and destination locks a sync takes: re-plan, check the review still holds, back up the
    worksheet and send ``build``'s requests in one batch. ``build(snapshot, plan, config, credentials)`` returns
    (change, requests), or None when there is nothing to change. Returns (change, config)."""
    event = Event.objects.select_for_update(no_key=True).get(pk=event.pk)
    config = _config_for(event)
    worksheet, snapshot, plan, credentials = _prepare(event, config, lock=True)
    if plan.fingerprint != expected_fingerprint:
        raise RegistrationSyncConflict(_STALE)
    built = build(snapshot, plan, config, credentials)
    if built is None:
        raise RegistrationSyncConflict(_NOTHING_TO_MOVE)
    change, requests = built
    if change.blockers:
        raise RegistrationSyncConflict(" ".join(change.blockers))
    if read_snapshot(worksheet).fingerprint() != snapshot.fingerprint():
        raise RegistrationSyncConflict(_STALE)
    backup_worksheet(worksheet)
    try:
        spreadsheet_for(worksheet).batch_update({"requests": requests})
    except Exception as exc:
        raise RegistrationSyncError(f"Google Sheets refused the change; nothing was changed: {exc}") from exc
    return change, config


def review_table_move(event, *, to_row, to_column, config=None):
    """What moving the table to (``to_row``, ``to_column``) would do, read only: the summary and the plan
    fingerprint a confirmation must still match."""
    config = config or _config_for(event)
    snapshot, plan = _inspect(event, config)
    move = plan_table_move(snapshot, plan, config.header_row, to_row, to_column)
    if move is None:
        raise RegistrationSyncError(_NOTHING_TO_MOVE)
    return {**move.summary(), "fingerprint": plan.fingerprint}


def move_registration_table(event, *, to_row, to_column, expected_fingerprint):
    """Back up the worksheet, then move the synced table to (``to_row``, ``to_column``) and point the header row
    setting at it. Returns the new range."""

    def build(snapshot, plan, config, credentials):
        move = plan_table_move(snapshot, plan, config.header_row, to_row, to_column)
        if move is None or move.blockers:
            return move and (move, [])
        email = service_account_email(credentials)
        return move, move_requests(snapshot, plan, move, event_id=event.pk, editor_email=email)

    with transaction.atomic():
        move, config = _change_locked(event, expected_fingerprint, build)
        # Mappings apply only before the first sync; the table's columns now live in the moved metadata.
        RegistrationSheetSyncConfig.objects.filter(pk=config.pk).update(header_row=to_row, column_mappings={})
    return move.target


def review_column_order(event, *, order, config=None):
    """What putting the synced table's included columns in ``order`` would do, read only."""
    config = config or _config_for(event)
    snapshot, plan = _inspect(event, config)
    result = plan_column_order(snapshot, plan, registration_fields(event, config), config.header_row, order)
    if result is None:
        raise RegistrationSyncError(_NOTHING_TO_MOVE)
    return {**result.summary(), "fingerprint": plan.fingerprint}


def reorder_registration_columns(event, *, order, expected_fingerprint):
    """Back up the worksheet, then move whole columns so the synced table's included fields read ``order``."""

    def build(snapshot, plan, config, _credentials):
        result = plan_column_order(snapshot, plan, registration_fields(event, config), config.header_row, order)
        if result is None or result.blockers:
            return result and (result, [])
        return result, reorder_requests(snapshot, result)

    with transaction.atomic():
        result, _ = _change_locked(event, expected_fingerprint, build)
    return result.summary()["moved"]
