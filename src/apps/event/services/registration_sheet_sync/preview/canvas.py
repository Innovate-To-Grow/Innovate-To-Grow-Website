"""The table editor's picture of the selected tab: the first rows of what the tab holds, the column each registration
field is planned for, the row new registrations start at, and whether the table can still be placed, or, once synced, moved. The sheet-sync
page's editor (static/event/js/sheet_editor/) draws it as a grid and lets staff drag the table to a place, which
fills in the header row and each field's Sheet column; nothing here is written."""

from ..move.plan import table_for_editor
from ..worksheet.snapshot import next_free_row

ROWS = 50  # Rows of the tab drawn with their values; the rest are summed up as one row.
CELL_CHARS = 60  # A cell's text is cut to this many characters.
MIN_COLUMNS = 26  # Columns drawn at least (A–Z), when the grid has that many.
EXTRA_COLUMNS = 4  # Blank columns drawn past the last one in use, to drag the table into.


def _text(cell):
    text = str(cell)
    return text if len(text) <= CELL_CHARS else f"{text[: CELL_CHARS - 1]}…"


def _fields(plan, fields):
    """Every field, in the page's order, with the column it is planned for (or still bound to, when turned off)."""
    planned = {item["key"]: item for item in plan.columns}
    result = []
    for definition in fields:
        item = planned.get(definition.key)
        bound = definition.key in plan.bindings and definition.key not in plan.new_bindings
        result.append(
            {
                "key": definition.key,
                "label": item["label"] if item else definition.label,
                "enabled": definition.enabled,
                "required": definition.key in {"registration_id", "status"},
                "column": item["column"] if item else plan.bindings.get(definition.key) if bound else None,
                "locked": bound,
            }
        )
    return result


def sheet_canvas(snapshot, plan, header_row, fields):
    """What the editor draws for this snapshot and plan; ``fields`` are the plan's ``RegistrationField`` entries."""
    values = snapshot.values
    described = _fields(plan, fields)
    columns = [field["column"] for field in described if field["column"]]
    used = max((len(row) for row in values), default=0)
    drawn = max(min(snapshot.column_count, MIN_COLUMNS), used, *columns, 0) + EXTRA_COLUMNS
    return {
        "title": snapshot.title,
        "managed": plan.managed,
        "header_row": header_row,
        "next_row": next_free_row(snapshot, header_row),
        "added": plan.counts["added"],
        "grid": {"rows": snapshot.row_count, "columns": snapshot.column_count},
        "rows": [[_text(cell) for cell in row[:drawn]] for row in values[:ROWS]],
        "more_rows": max(len(values) - ROWS, 0),
        "columns": drawn,
        "fields": described,
        "conflicts": plan.conflicts,
        "table": table_for_editor(snapshot, plan, header_row),
    }
