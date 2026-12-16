"""The preview's map of the selected tab, column by column: what each column holds now, which columns the sync keeps
or binds, the header row, the rows new registrations go to, and plain warnings when the columns do not start at A."""

from ..worksheet.snapshot import next_free_row

# Side-by-side columns of these kinds are drawn as one span from this many on.
_RUNS = {"blank": 3, "other": 12}
_WRITTEN = ("keep", "adopt", "new")  # Columns the sync writes.
_MANAGED = (*_WRITTEN, "paused")  # Columns this event owns, written or not.


def column_letter(column):
    """The A1 letters of a 1-based column: 1 is A, 27 is AA, 31 is AE."""
    letters = ""
    while column > 0:
        column, remainder = divmod(column - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def _span(first, last):
    return column_letter(first) if first == last else f"{column_letter(first)}–{column_letter(last)}"


def _spans(columns):
    """Sorted columns as spans of neighbours: [1, 2, 3, 27] is "A–C, AA"."""
    spans = []
    for column in columns:
        if spans and column == spans[-1][1] + 1:
            spans[-1][1] = column
        else:
            spans.append([column, column])
    return ", ".join(_span(first, last) for first, last in spans)


def _count(number, noun):
    return f"{number} {noun}{'' if number == 1 else 's'}"


def _kind(item, column, paused, used):
    if item:
        return "keep" if item["action"] == "keep" else "adopt" if column in used else "new"
    return "paused" if column in paused else "other" if column in used else "blank"


def _filled(rows):
    return {index + 1 for row in rows for index, cell in enumerate(row) if str(cell).strip()}


def _cells(snapshot, plan, header_row, field_labels):
    """One entry per column, from A to the last column that is in the grid, holds a value, or is bound."""
    header = snapshot.values[header_row - 1] if len(snapshot.values) >= header_row else []
    planned = {item["column"]: item for item in plan.columns}
    # Bound columns of fields that are turned off: still this event's, but no longer written.
    paused = {column: key for key, column in plan.bindings.items() if column not in planned}
    used, below = _filled(snapshot.values), _filled(snapshot.values[header_row:])
    cells = []
    for column in range(1, max([snapshot.column_count, *planned, *paused, *used]) + 1):
        item = planned.get(column)
        current = str(header[column - 1]) if column <= len(header) else ""
        key = item["key"] if item else paused.get(column, "")
        kind = _kind(item, column, paused, used)
        cells.append(
            {
                "column": column,
                "letter": column_letter(column),
                "count": 1,
                "kind": kind,
                "written": kind in _WRITTEN,
                "key": key,
                "field": field_labels.get(key, key),
                "header": item["label"] if item else current,
                "replaces": current if item and current.strip() and current != item["label"] else "",
                "has_rows": column in below,
                "beyond_grid": column > snapshot.column_count,
                "gap": False,
            }
        )
    return cells


def _mark_gap(cells):
    """Flag the blank columns before the first managed column, and return that column's index (None if none)."""
    first = next((index for index, cell in enumerate(cells) if cell["kind"] in _MANAGED), None)
    for cell in cells[: first or 0]:
        cell["gap"] = cell["kind"] == "blank"
    return first


def _merged(run):
    labels = [cell["header"] for cell in run if cell["header"].strip()]
    return {
        **run[0],
        "letter": _span(run[0]["column"], run[-1]["column"]),
        "count": len(run),
        "header": ", ".join(labels),
        "has_rows": any(cell["has_rows"] for cell in run),
    }


def _segments(cells):
    """The columns to draw, with each long run of blank (or of unrelated) columns merged into one span."""
    segments, run = [], []
    for cell in [*cells, None]:
        if cell and run and (cell["kind"], cell["gap"]) == (run[0]["kind"], run[0]["gap"]):
            run.append(cell)
            continue
        segments.extend([_merged(run)] if run and len(run) >= _RUNS[run[0]["kind"]] else run)
        run = [cell] if cell and cell["kind"] in _RUNS else []
        if cell and not run:
            segments.append(cell)
    return segments


def _held(columns):
    return f"column {_spans(columns)} holds" if len(columns) == 1 else f"columns {_spans(columns)} hold"


def _start_message(cells, first):
    """Return ``(warning, note)`` for managed columns that do not start at A."""
    start, before = cells[first], cells[:first]
    blank = sum(1 for cell in before if cell["gap"])
    held = _held([cell["column"] for cell in before if not cell["gap"]])
    if start["kind"] in ("keep", "paused"):
        if not blank:
            return "", f"Managed columns start at {start['letter']}; {held} other content, left as it is."
        return (
            f"Managed columns start at {start['letter']} — {_count(blank, 'blank column')} before them. To move them "
            "to column A, set the timing to Manual only, delete those whole columns in Google Sheets and preview "
            "again; never cut and paste the cells.",
            "",
        )
    if not blank:
        return f"Sync would start at {start['letter']}, not A: {held} other content, left as it is.", ""
    return (
        f"Sync would start at {start['letter']} — {_count(blank, 'blank column')} before it. To start at column A, "
        "clear the tab's other cells, use an empty tab, or set a Sheet column for each field.",
        "",
    )


def _messages(cells, first, column_count):
    warning, note = _start_message(cells, first) if first else ("", "")
    warnings, notes = [warning] if warning else [], [note] if note else []
    for index in range((first or 0) + 1, len(cells)):
        if cells[index]["kind"] == "new" and cells[index - 1]["kind"] == "blank":
            blank = next(back for back in range(1, index + 1) if cells[index - back]["kind"] != "blank") - 1
            notes.append(
                f"New columns would be added at {cells[index]['letter']}, after {_count(blank, 'blank column')}."
            )
    written = [cell["column"] for cell in cells if cell["written"]]
    if written and max(written) > column_count:
        notes.append(f"The grid grows from {column_count} to {max(written)} columns to fit the new columns.")
    return warnings, notes


def _rows(snapshot, plan, header_row):
    next_row, added, last = next_free_row(snapshot, header_row), plan.counts["added"], len(snapshot.values)
    return {
        "header": header_row,
        "above": f"1–{header_row - 1}" if header_row > 2 else "1" if header_row == 2 else "",
        "existing": f"{header_row + 1}–{last}" if last > header_row + 1 else str(last) if last > header_row else "",
        "next": next_row,
        "added": added,
        "new": f"{next_row}–{next_row + added - 1}" if added > 1 else str(next_row),
    }


def _summary(title, cells, rows):
    where = _spans([cell["column"] for cell in cells if cell["written"]])
    if rows["added"]:
        rows_text = f"row {rows['new']}" if rows["added"] == 1 else f"rows {rows['new']}"
        return (
            f"{_count(rows['added'], 'new registration')} will be written to “{title}”, {rows_text}, columns {where}."
        )
    return f"New registrations will be written to “{title}” from row {rows['next']}, columns {where}."


def sheet_layout(snapshot, plan, header_row, field_labels):
    """The map of the selected tab that the preview draws; ``field_labels`` names each field key."""
    cells = _cells(snapshot, plan, header_row, field_labels)
    first = _mark_gap(cells)
    warnings, notes = _messages(cells, first, snapshot.column_count)
    rows = _rows(snapshot, plan, header_row)
    return {
        "title": snapshot.title,
        "segments": _segments(cells),
        "rows": rows,
        "first_column": cells[first]["letter"] if first is not None else "",
        "blank_before": sum(1 for cell in cells if cell["gap"]),
        "warnings": warnings,
        "notes": notes,
        "summary": _summary(snapshot.title, cells, rows),
        "grid": {"rows": snapshot.row_count, "columns": snapshot.column_count},
    }
