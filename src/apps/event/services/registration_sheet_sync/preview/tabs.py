"""Every tab of the selected spreadsheet for the preview: name, grid size, whether it is the selected one, whether a
registration sync manages it, and the labels in its header row. Two reads (tab properties with their column metadata,
then every header row in one batch); never writes."""

import re

from ..worksheet.snapshot import METADATA_PREFIX, spreadsheet_for
from .letters import column_letter

_FIELDS = (
    "sheets(properties(sheetId,title,index,sheetType,hidden,gridProperties(rowCount,columnCount)),"
    "data(columnMetadata(developerMetadata(metadataKey))))"
)
_BACKUP = re.compile(r" backup \d{8}-\d{6}-\d{6}$")  # The title ``backup_worksheet`` gives a copy.
_READ_HEADERS = 30  # Header rows read in one request, in tab order; keeps the request URL short.
_LABELS = 4  # Header labels shown per tab.


def _range(title, header_row):
    """The header row of a tab in A1 notation, the title quoted as Google expects."""
    return "'{}'!{}:{}".format(title.replace("'", "''"), header_row, header_row)


def _managed_by(sheet, event_id):
    keys = {
        entry.get("metadataKey", "")
        for grid in sheet.get("data", [])
        for column in grid.get("columnMetadata", [])
        for entry in column.get("developerMetadata", [])
    }
    owners = {key.removeprefix(METADATA_PREFIX) for key in keys if key.startswith(METADATA_PREFIX)}
    if not owners:
        return ""
    return "this event" if owners == {str(event_id)} else "another event"


def _tab(sheet, selected_id, event_id):
    properties = sheet.get("properties", {})
    grid = properties.get("gridProperties", {})
    title = properties.get("title", "")
    columns = int(grid.get("columnCount", 0))
    return {
        "gid": properties.get("sheetId", 0),
        "title": title,
        "is_grid": properties.get("sheetType", "GRID") == "GRID",
        "rows": int(grid.get("rowCount", 0)),
        "columns": columns,
        "last_letter": column_letter(columns),
        "hidden": bool(properties.get("hidden")),
        "selected": properties.get("sheetId", 0) == selected_id,
        "managed_by": _managed_by(sheet, event_id),
        "backup": bool(_BACKUP.search(title)),
        "header": [],
        "more_labels": 0,
        "header_read": False,
    }


def _read_headers(spreadsheet, tabs, header_row):
    """Fill in each tab's header labels from one batched read of the header rows."""
    readable = [tab for tab in tabs if tab["is_grid"] and tab["rows"] >= header_row][:_READ_HEADERS]
    if not readable:
        return
    response = spreadsheet.values_batch_get([_range(tab["title"], header_row) for tab in readable])
    for tab, value_range in zip(readable, response.get("valueRanges", []), strict=False):
        rows = value_range.get("values") or [[]]
        labels = [str(cell).strip() for cell in rows[0] if str(cell).strip()]
        tab.update(header=labels[:_LABELS], more_labels=max(len(labels) - _LABELS, 0), header_read=True)


def spreadsheet_tabs(worksheet, *, header_row, event_id):
    """The spreadsheet's tabs in their order. A failed read is reported in ``error``, so the rest of the preview
    still shows."""
    spreadsheet = spreadsheet_for(worksheet)
    try:
        sheets = spreadsheet.fetch_sheet_metadata(params={"fields": _FIELDS}).get("sheets", [])
    except Exception as exc:
        return {"tabs": [], "header_row": header_row, "error": f"Unable to list the spreadsheet's tabs: {exc}"}
    tabs = [_tab(sheet, worksheet.id, event_id) for sheet in sheets]
    try:
        _read_headers(spreadsheet, tabs, header_row)
    except Exception as exc:
        return {"tabs": tabs, "header_row": header_row, "error": f"Unable to read the tabs' header rows: {exc}"}
    return {"tabs": tabs, "header_row": header_row, "error": ""}
