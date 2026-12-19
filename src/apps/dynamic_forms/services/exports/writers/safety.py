"""Cell hygiene shared by the CSV and XLSX writers: every value is literal data, never a formula.

Respondent answers and admin-authored labels are untrusted. A text cell whose first non-blank character is one of the
spreadsheet formula triggers (``= + - @``), or that starts with a tab or carriage return, is prefixed with a single
quote, as ``apps.core.services.helpers.sheets_safety.safe_sheet_value`` does; unlike that helper, leading whitespace
does not hide a trigger here (" =HYPERLINK(...)" is neutralized too). Control characters that make a workbook
unreadable are removed and very long text is truncated below Excel's per-cell limit. Numbers stay numbers; text that
only looks numeric (phone numbers, "00123") stays text.
"""

import math
from decimal import Decimal

from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

from apps.core.services.helpers.sheets_safety import FORMULA_TRIGGERS

MAX_CELL_CHARS = 32_000
TRUNCATED_MARK = " [truncated]"
_LEADING_CONTROL = ("\t", "\r")


def neutralize(text: str) -> str:
    """``text`` with a leading single quote when a spreadsheet could read it as a formula."""
    if text.startswith(_LEADING_CONTROL) or text.lstrip().startswith(FORMULA_TRIGGERS):
        return f"'{text}"
    return text


def sheet_text(value) -> str:
    """Neutralized, printable text for one cell (``None`` is blank)."""
    if value is None:
        return ""
    text = ILLEGAL_CHARACTERS_RE.sub("", str(value))
    if len(text) > MAX_CELL_CHARS:
        text = text[: MAX_CELL_CHARS - len(TRUNCATED_MARK)] + TRUNCATED_MARK
    return neutralize(text)


def cell_value(value):
    """A finite number as is, a boolean as Yes/No, anything else as neutralized text."""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, int):
        return value
    if isinstance(value, float | Decimal):
        return value if math.isfinite(value) else sheet_text(value)
    return sheet_text(value)
