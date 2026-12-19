"""Streaming spreadsheet writers: rows go straight to a file on disk, never into a list in memory.

``CsvSheet`` writes UTF-8 with a byte order mark (so Excel detects the encoding). ``XlsxSheet`` is an openpyxl
write-only workbook: a bold, frozen header row, fixed column widths, numbers as numbers and every text cell typed as
text (number format "@") so phone numbers and "00123" keep their exact digits. Text cells are always string cells:
openpyxl would otherwise store an answer such as "#N/A" as an error value instead of the literal text.
"""

import contextlib
import csv

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from .safety import cell_value, sheet_text

CSV_ENCODING = "utf-8-sig"
SHEET_TITLE = "Responses"
TEXT_FORMAT = "@"
TEXT_TYPE = "s"
MIN_WIDTH = 10
MAX_WIDTH = 60


def column_width(header: str) -> int:
    return max(MIN_WIDTH, min(len(header) + 4, MAX_WIDTH))


def _text_cell(sheet, value: str) -> WriteOnlyCell:
    cell = WriteOnlyCell(sheet, value=value)
    cell.data_type, cell.number_format = TEXT_TYPE, TEXT_FORMAT
    return cell


def _csv_value(value) -> str:
    value = cell_value(value)
    return value if isinstance(value, str) else str(value)


class CsvSheet:
    def __init__(self, path, headers):
        self._file = open(path, "w", encoding=CSV_ENCODING, newline="")  # noqa: SIM115 - closed by close()
        self._writer = csv.writer(self._file, lineterminator="\r\n")
        self._writer.writerow([sheet_text(header) for header in headers])

    def write_row(self, values) -> None:
        self._writer.writerow([_csv_value(value) for value in values])

    def close(self) -> None:
        self._file.close()

    def discard(self) -> None:
        self._file.close()


class XlsxSheet:
    def __init__(self, path, headers, widths=None):
        self._path = path
        self._workbook = Workbook(write_only=True)
        self._sheet = self._workbook.create_sheet(SHEET_TITLE)
        widths = list(widths or ()) or [column_width(header) for header in headers]
        for index, width in enumerate(widths, start=1):
            self._sheet.column_dimensions[get_column_letter(index)].width = width
        self._sheet.freeze_panes = "A2"
        bold = Font(bold=True)
        wrap = Alignment(vertical="top", wrap_text=True)
        row = []
        for header in headers:
            cell = _text_cell(self._sheet, sheet_text(header))
            cell.font, cell.alignment = bold, wrap
            row.append(cell)
        self._sheet.append(row)

    def _cell(self, value):
        value = cell_value(value)
        if not isinstance(value, str):
            return value
        return _text_cell(self._sheet, value) if value else None

    def write_row(self, values) -> None:
        self._sheet.append([self._cell(value) for value in values])

    def close(self) -> None:
        self._workbook.save(self._path)

    def discard(self) -> None:
        """Abandon the workbook and remove openpyxl's scratch file of the rows written so far."""
        sheet, self._workbook = self._sheet, None
        with contextlib.suppress(OSError, ValueError):  # already gone: nothing left to remove
            sheet.close()  # finishes the scratch file (discard only runs before ``close``)
            sheet._writer.cleanup()
