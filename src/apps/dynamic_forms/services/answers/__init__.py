"""Answer snapshots (DESIGN 3.6): building, displaying and exporting stored answers (no database access).

- snapshot_answer(item, value, **extra) -> entry; build_answers_snapshot(items, values, extras) -> document
- display_value(entry) -> str; export_cells(entry, *, file_paths=None) -> [(column_suffix, value)]
- document helpers: build_snapshot_document, document_entries, entries_by_id, answers_from_document,
  respondent_name, search_text, snapshot_files, snapshot_upload_ids
"""

from .display import compute_display, display_value, local_datetime_text
from .document import (
    GUEST_LABEL,
    SNAPSHOT_FORMAT,
    answers_from_document,
    build_answers_snapshot,
    build_snapshot_document,
    document_entries,
    empty_snapshot_document,
    entries_by_id,
    respondent_name,
    search_text,
    snapshot_files,
    snapshot_upload_ids,
)
from .export import EXPORT_SEPARATOR, SUFFIX_LABELS, export_cells, export_suffixes
from .snapshot import VERIFICATION_KINDS, option_labels, snapshot_answer

__all__ = [
    "EXPORT_SEPARATOR",
    "GUEST_LABEL",
    "SNAPSHOT_FORMAT",
    "SUFFIX_LABELS",
    "VERIFICATION_KINDS",
    "answers_from_document",
    "build_answers_snapshot",
    "build_snapshot_document",
    "compute_display",
    "display_value",
    "document_entries",
    "empty_snapshot_document",
    "entries_by_id",
    "export_cells",
    "export_suffixes",
    "local_datetime_text",
    "option_labels",
    "respondent_name",
    "search_text",
    "snapshot_answer",
    "snapshot_files",
    "snapshot_upload_ids",
]
