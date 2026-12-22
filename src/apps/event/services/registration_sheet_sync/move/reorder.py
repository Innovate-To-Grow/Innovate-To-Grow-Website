"""Reordering the columns of a synced registration table: which whole columns move, and the batchUpdate that moves
them.

The table's included, bound fields trade places among the columns they hold now; every other column (a field turned
off, an organizer's own column between the table's columns) keeps its place. Columns move whole with Google's
``moveDimension``, so each row's cells stay together, and the event's column metadata, the Registration ID protection
and the hidden flag move with their column: the next sync finds every field where it went. Content above the header
row moves with its column too, which the review warns about.
"""

from dataclasses import dataclass, field

from ..preview.letters import column_letter
from .plan import _UNRESOLVED, _cells, _filled

_SHOWN_COLUMNS = 6  # Columns named in the review's summary; the rest are counted.


@dataclass
class ColumnOrder:
    before: list  # each column of the span, left to right: a field key, or None for a column that stays put
    after: list
    first_column: int
    labels: dict
    blockers: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    def summary(self):
        moved = [
            f"{column_letter(self.first_column + index)} {self.labels[key]}"
            for index, key in enumerate(self.after)
            if key is not None and key != self.before[index]
        ]
        shown = ", ".join(moved[:_SHOWN_COLUMNS]) + (
            f" and {len(moved) - _SHOWN_COLUMNS} more" if len(moved) > _SHOWN_COLUMNS else ""
        )
        return {
            "order": [key for key in self.after if key is not None],
            "moved": shown,
            "blockers": self.blockers,
            "warnings": self.warnings,
        }


def plan_column_order(snapshot, plan, fields, header_row, order):
    """The reorder of the synced table's included fields into ``order`` (field keys, left to right). Returns None
    when the tab holds no synced table."""
    enabled = {definition.key for definition in fields if definition.enabled}
    placed = {key: column for key, column in plan.bindings.items() if key not in plan.new_bindings and key in enabled}
    if not plan.managed or not placed:
        return None
    first, last = min(placed.values()), max(placed.values())
    at = {column: key for key, column in placed.items()}
    before = [at.get(column) for column in range(first, last + 1)]
    labels = {item["key"]: item["label"] for item in plan.columns}
    result = ColumnOrder(before, list(before), first, labels)
    if plan.conflicts or plan.requires_adoption:
        result.blockers.append(_UNRESOLVED)
    if sorted(order) != sorted(placed) or len(set(order)) != len(order):
        result.blockers.append("Reorder every column of the synced table, each once. Load the page again.")
        return result
    keys = iter(order)
    result.after = [next(keys) if key is not None else None for key in before]
    if result.after == before:
        result.blockers.append("The columns are already in this order.")
        return result
    changed = {first + index for index, key in enumerate(before) if key != result.after[index]}
    above = [(row, column) for row, column in _filled(snapshot) if row < header_row and column in changed]
    if above:
        result.warnings.append(
            f"{_cells(above)} above the table move with their columns, since whole columns are moved."
        )
    return result


def reorder_requests(snapshot, result):
    """``moveDimension`` requests that turn ``before`` into ``after``, one column at a time from the left. Google
    applies the batch in order, all or nothing."""
    current = list(range(len(result.before)))  # positions in the original span
    wanted = [result.before.index(key) if key is not None else index for index, key in enumerate(result.after)]
    requests = []
    for index, source in enumerate(wanted):
        position = current.index(source)
        if position == index:
            continue
        start = result.first_column - 1 + position
        requests.append(
            {
                "moveDimension": {
                    "source": {
                        "sheetId": snapshot.sheet_id,
                        "dimension": "COLUMNS",
                        "startIndex": start,
                        "endIndex": start + 1,
                    },
                    "destinationIndex": result.first_column - 1 + index,
                }
            }
        )
        current.insert(index, current.pop(position))
    return requests
