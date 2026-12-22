"""Where a synced registration table can move on its worksheet, what refuses a move, and what a move warns about
(requests.py makes it).

A synced (managed) table is the block from its header row to the last row with content, across its bound columns
and any organizer columns between them. A move cuts that block and pastes it at a new top-left cell, and moves this
event's column and header-row metadata, the Registration ID protection and the hidden ID column with it, so the sync
manages the table again at its new place. A move that would paste over other content is refused. Cells outside the
block never move, so content beside the table's rows stays behind and no longer lines up with its registrations, and
new registrations go below the last row with content (``snapshot.next_free_row``), which may leave a gap under the
moved table: those are warnings the operator acknowledges in the review.
"""

from dataclasses import dataclass, field

from ..preview.letters import column_letter
from ..worksheet.columns import _MAX_COLUMN

MAX_HEADER_ROW = 1000  # The header row setting's own limit (RegistrationSheetSyncConfig.header_row).
_SHOWN = 3  # Cells named in a refusal; the rest are counted.
_UNRESOLVED = "Resolve the worksheet's conflicts before moving the table."


@dataclass
class TableMove:
    header_row: int
    last_row: int
    first_column: int
    last_column: int
    to_row: int
    to_column: int
    blockers: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    @property
    def height(self):
        return self.last_row - self.header_row + 1

    @property
    def width(self):
        return self.last_column - self.first_column + 1

    @property
    def row_shift(self):
        return self.to_row - self.header_row

    @property
    def column_shift(self):
        return self.to_column - self.first_column

    def _range(self, row, column):
        last = f"{column_letter(column + self.width - 1)}{row + self.height - 1}"
        return f"{column_letter(column)}{row}:{last}"

    @property
    def source(self):
        return self._range(self.header_row, self.first_column)

    @property
    def target(self):
        return self._range(self.to_row, self.to_column)

    def summary(self):
        return {
            "source": self.source,
            "target": self.target,
            "to_row": self.to_row,
            "to_column": self.to_column,
            "blockers": self.blockers,
            "warnings": self.warnings,
        }

    def in_source(self, row, column):
        return row >= self.header_row and self.first_column <= column <= self.last_column

    def in_target(self, row, column):
        return self.to_row <= row < self.to_row + self.height and self.to_column <= column < self.to_column + self.width


def _filled(snapshot):
    for row, values in enumerate(snapshot.values, start=1):
        for column, value in enumerate(values, start=1):
            if str(value).strip():
                yield row, column


def _cells(cells):
    named = ", ".join(f"{column_letter(column)}{row}" for row, column in cells[:_SHOWN])
    return named + (f" and {len(cells) - _SHOWN} more" if len(cells) > _SHOWN else "")


def table_extent(snapshot, plan, header_row):
    """(last row, first column, last column) of the synced table, or None when the tab holds no synced table."""
    columns = [column for key, column in plan.bindings.items() if key not in plan.new_bindings]
    if not plan.managed or not columns:
        return None
    return max(header_row, len(snapshot.values)), min(columns), max(columns)


def _outside(snapshot, move):
    """Cells with content that are not part of the table and so never move."""
    return [(row, column) for row, column in _filled(snapshot) if not move.in_source(row, column)]


def _beside_message(cells):
    return (
        f"{_cells(cells)} beside the table's rows stay where they are, so they no longer line up with the "
        "registrations next to them."
    )


def table_for_editor(snapshot, plan, header_row):
    """The synced table's block for the editor: why it cannot move (``blocked``, only while the worksheet has
    conflicts) and what stays behind when it moves (``beside``); None when the tab has no synced table."""
    extent = table_extent(snapshot, plan, header_row)
    if extent is None:
        return None
    move = TableMove(header_row, extent[0], extent[1], extent[2], header_row, extent[1])
    beside = [(row, column) for row, column in _outside(snapshot, move) if row >= header_row]
    return {
        "last_row": move.last_row,
        "first_column": move.first_column,
        "last_column": move.last_column,
        "blocked": _UNRESOLVED if plan.conflicts or plan.requires_adoption else "",
        "beside": _beside_message(beside) if beside else "",
    }


def _warn(move, outside):
    beside = [(row, column) for row, column in outside if row >= move.header_row]
    if beside:
        move.warnings.append(_beside_message(beside))
    last_row = move.to_row + move.height - 1
    joined = [(row, column) for row, column in outside if move.to_row <= row <= last_row and row < move.header_row]
    if joined:
        move.warnings.append(f"{_cells(joined)} will sit beside the moved table's rows.")
    below = max((row for row, _ in outside if row > last_row), default=0)
    if below:
        move.warnings.append(
            f"Row {below} holds other content below the moved table, so new registrations go to row {below + 1}, "
            f"not row {last_row + 1} right below it."
        )


def plan_table_move(snapshot, plan, header_row, to_row, to_column):
    """The move of the synced table to (``to_row``, ``to_column``): what refuses it (``blockers``) and what the
    operator must accept (``warnings``). Returns None when there is no synced table to move."""
    extent = table_extent(snapshot, plan, header_row)
    if extent is None:
        return None
    move = TableMove(header_row, extent[0], extent[1], extent[2], to_row, to_column)
    if plan.conflicts or plan.requires_adoption:
        move.blockers.append(_UNRESOLVED)
    if not 1 <= to_row <= MAX_HEADER_ROW or to_column < 1 or to_column + move.width - 1 > _MAX_COLUMN:
        move.blockers.append(f"The table can't start at row {to_row}, column {to_column}.")
    elif (to_row, to_column) == (header_row, move.first_column):
        move.blockers.append(f"The table already starts at {column_letter(to_column)}{to_row}.")
    if move.blockers:
        return move
    outside = _outside(snapshot, move)
    covered = [(row, column) for row, column in outside if move.in_target(row, column)]
    if covered:
        move.blockers.append(
            f"{_cells(covered)} hold content where the table would go, and a move never writes over content. "
            "Choose an empty area, or clear those cells first."
        )
    else:
        _warn(move, outside)
    return move
