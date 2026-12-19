"""The one batchUpdate that moves a synced table (see plan.py): grid growth, the cut and paste, this event's metadata,
and the hidden, protected Registration ID column. Google applies it all or nothing."""

from ..worksheet.batch_updates import _id_protection_requests
from ..worksheet.snapshot import HEADER_MARKER, LABEL_METADATA_PREFIX, METADATA_PREFIX


def _moved_metadata(snapshot, move, event_id):
    """Every metadata entry of this event on the tab, at its new place: column entries shift with the table, and the
    header-row marker goes to the new header row."""
    own = (f"{METADATA_PREFIX}{event_id}", f"{LABEL_METADATA_PREFIX}{event_id}")
    requests = []
    for entry in snapshot.metadata:
        span = dict(entry.get("location", {}).get("dimensionRange", {}))
        if entry.get("metadataKey") not in own or entry.get("metadataId") is None or not span:
            continue
        start = span.get("startIndex", 0)
        if span.get("dimension") == "ROWS" and entry.get("metadataValue") == HEADER_MARKER:
            start = move.to_row - 1
        elif span.get("dimension") == "COLUMNS":
            start += move.column_shift
        else:
            continue
        span.update(sheetId=snapshot.sheet_id, startIndex=start, endIndex=start + 1)
        requests.append(
            {
                "updateDeveloperMetadata": {
                    "dataFilters": [{"developerMetadataLookup": {"metadataId": entry["metadataId"]}}],
                    "developerMetadata": {"location": {"dimensionRange": span}},
                    "fields": "location",
                }
            }
        )
    return requests


def _hidden(snapshot, column, hidden):
    return {
        "updateDimensionProperties": {
            "range": {
                "sheetId": snapshot.sheet_id,
                "dimension": "COLUMNS",
                "startIndex": column - 1,
                "endIndex": column,
            },
            "properties": {"hiddenByUser": hidden},
            "fields": "hiddenByUser",
        }
    }


def move_requests(snapshot, plan, move, *, event_id, editor_email=""):
    """The batchUpdate that moves the table: grid growth, the cut and paste, metadata, the hidden, protected ID
    column. Google applies it all or nothing."""
    sheet = snapshot.sheet_id
    requests = [
        {"appendDimension": {"sheetId": sheet, "dimension": dimension, "length": needed - current}}
        for dimension, current, needed in (
            ("ROWS", snapshot.row_count, move.to_row + move.height - 1),
            ("COLUMNS", snapshot.column_count, move.to_column + move.width - 1),
        )
        if needed > current
    ]
    requests.append(
        {
            "cutPaste": {
                "source": {
                    "sheetId": sheet,
                    "startRowIndex": move.header_row - 1,
                    "endRowIndex": move.last_row,
                    "startColumnIndex": move.first_column - 1,
                    "endColumnIndex": move.last_column,
                },
                "destination": {"sheetId": sheet, "rowIndex": move.to_row - 1, "columnIndex": move.to_column - 1},
                "pasteType": "PASTE_NORMAL",
            }
        }
    )
    requests.extend(_moved_metadata(snapshot, move, event_id))
    id_column = plan.bindings["registration_id"]
    requests.append(_hidden(snapshot, id_column, False))
    requests.append(_hidden(snapshot, id_column + move.column_shift, True))
    requests.extend(_id_protection_requests(snapshot, id_column + move.column_shift, event_id, editor_email))
    return requests
