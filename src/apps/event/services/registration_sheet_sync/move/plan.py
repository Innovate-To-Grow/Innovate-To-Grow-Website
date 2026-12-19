"""Where a synced registration table can move on its worksheet, and what refuses a move (requests.py makes it).

A synced (managed) table is the block from its header row to the last row with content, across its bound columns
and any organizer columns between them. A move cuts that block and pastes it at a new top-left cell, and moves this
event's column and header-row metadata, the Registration ID protection and the hidden ID column with it, so the next
sync finds the table at its new place. Cells outside the block never move, so content beside the table's rows would
no longer line up with its registrations: such a move is refused, and so is one onto (or above) other content. New
registrations go below the last row with content (``snapshot.next_free_row``), so after a move everything from the
header row down must belong to the table.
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
        }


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


def _beside(snapshot, move):
    """Cells with content in the table's rows but outside its columns: they would stay behind."""
    return [
        (row, column)
        for row, column in _filled(snapshot)
        if row >= move.header_row and not move.first_column <= column <= move.last_column
    ]


def _in_the_way(snapshot, move):
    """Cells with content, outside the table, in the rows the moved table would cover or grow into."""
    return [
        (row, column)
        for row, column in _filled(snapshot)
        if row >= move.to_row and row < move.header_row  # the table's own rows hold only the table (``_beside``)
    ]


def _beside_message(cells):
    return (
        f"{_cells(cells)} beside the table's rows hold content, which would no longer line up with the "
        "registrations after a move. Move or clear that content first, or keep the table where it is."
    )


def table_for_editor(snapshot, plan, header_row):
    """The synced table's block for the editor, and why it cannot move anywhere (empty when it can); None when the
    tab has no synced table."""
    extent = table_extent(snapshot, plan, header_row)
    if extent is None:
        return None
    move = TableMove(header_row, extent[0], extent[1], extent[2], header_row, extent[1])
    beside = _beside(snapshot, move)
    blocked = _UNRESOLVED if plan.conflicts or plan.requires_adoption else _beside_message(beside) if beside else ""
    return {
        "last_row": move.last_row,
        "first_column": move.first_column,
        "last_column": move.last_column,
        "blocked": blocked,
    }


def plan_table_move(snapshot, plan, header_row, to_row, to_column):
    """The move of the synced table to (``to_row``, ``to_column``) and what refuses it; ``blockers`` empty means it
    is safe. Returns None when there is no synced table to move."""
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
    beside = _beside(snapshot, move)
    if beside:
        move.blockers.append(_beside_message(beside))
    in_the_way = _in_the_way(snapshot, move) if not move.blockers else []
    if in_the_way:
        move.blockers.append(
            f"{_cells(in_the_way)} hold content in the rows the table would cover or grow into. Choose a place "
            "below every other cell, or clear those cells first."
        )
    return move
