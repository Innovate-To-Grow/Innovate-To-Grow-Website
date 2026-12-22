"""Managed export of an event's registrations to a Google Sheet.

``worksheet`` reads and writes the destination, ``plan`` decides what to write, ``sync`` runs a sync (inspect,
write, fresh worksheet, failures, entry points), ``schedule`` decides when, ``preview`` draws what a sync would do and ``move`` moves a synced table on its tab.
Callers import from this package.
"""

from .move.run import move_registration_table, reorder_registration_columns, review_column_order, review_table_move
from .plan.schema import available_registration_fields
from .preview.letters import column_letter
from .schedule.batching import schedule_registration_sync
from .sync.append import _flush_pending_sync
from .sync.create import create_registration_worksheet
from .sync.engine import sync_registrations_to_sheet
from .sync.prepare import inspect_registration_sheet
from .worksheet.sheets import GoogleCredentialConfig, RegistrationSyncError, _get_worksheet

DEBOUNCE_SECONDS = 15

__all__ = [
    "DEBOUNCE_SECONDS",
    "GoogleCredentialConfig",
    "RegistrationSyncError",
    "_flush_pending_sync",
    "_get_worksheet",
    "schedule_registration_sync",
    "sync_registrations_to_sheet",
    "inspect_registration_sheet",
    "create_registration_worksheet",
    "move_registration_table",
    "review_table_move",
    "reorder_registration_columns",
    "review_column_order",
    "available_registration_fields",
    "column_letter",
]
