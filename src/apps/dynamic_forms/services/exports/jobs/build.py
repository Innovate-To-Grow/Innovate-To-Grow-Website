"""Build an export's file in a working directory: one pass over the frozen responses, streaming every row and
attachment to disk.

- csv: ``<stem>.csv``; xlsx: ``<stem>.xlsx`` (the sheet itself, no archive).
- attachments_zip: ``Attachments/<0001_Name>/<file>`` only (+ ``Omissions.txt``).
- complete_zip: ``Responses.xlsx``, ``Responses.csv`` and the ``Attachments/`` tree (+ ``Omissions.txt``); the file
  columns of both sheets hold the archive path of each file.
"""

import os
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

from django.utils import timezone

from apps.dynamic_forms.constants import ExportFormat

from ..columns.fixed import EXPORT_TIMEZONE
from ..columns.plan import plan_columns
from ..requests.access import ZIP_FORMATS
from ..writers.attachments import ArchiveWriter
from ..writers.naming import export_file_stem
from ..writers.sheets import CsvSheet, XlsxSheet
from .responses import iter_responses

CSV_NAME = "Responses.csv"
XLSX_NAME = "Responses.xlsx"
EXTENSIONS = {ExportFormat.CSV: "csv", ExportFormat.XLSX: "xlsx"}


@dataclass
class BuildResult:
    path: str
    filename: str
    omissions: list = field(default_factory=list)
    entries: list = field(default_factory=list)


def _sheets(fmt: str, plan, workdir: str) -> dict:
    sheets = {}
    if fmt in (ExportFormat.XLSX, ExportFormat.COMPLETE_ZIP):
        sheets[XLSX_NAME] = XlsxSheet(os.path.join(workdir, XLSX_NAME), plan.headers, plan.widths)
    if fmt in (ExportFormat.CSV, ExportFormat.COMPLETE_ZIP):
        sheets[CSV_NAME] = CsvSheet(os.path.join(workdir, CSV_NAME), plan.headers)
    return sheets


def _write_rows(export, selection, plan, sheets: dict, archive, progress) -> None:
    for response, uploads in iter_responses(export, selection, with_uploads=archive is not None):
        file_cells = archive.add_response(response, uploads) if archive is not None else None
        if plan is not None:
            row = plan.row(response, selection.version_numbers.get(response.version_id), file_cells)
            for sheet in sheets.values():
                sheet.write_row(row)
        progress.advance()


def build_artifact(export, selection, *, workdir: str, progress) -> BuildResult:
    """Write ``export``'s file under ``workdir`` and return where it is and how it should be named."""
    fmt = export.format
    stem = export_file_stem(export.form.title, timezone.localdate(timezone=ZoneInfo(EXPORT_TIMEZONE)))
    plan = None if fmt == ExportFormat.ATTACHMENTS_ZIP else plan_columns(export.form, selection.version_ids)
    sheets = _sheets(fmt, plan, workdir) if plan is not None else {}
    archive = ArchiveWriter(os.path.join(workdir, "export.zip"), workdir) if fmt in ZIP_FORMATS else None
    try:
        _write_rows(export, selection, plan, sheets, archive, progress)
    except BaseException:
        for handle in [*sheets.values(), archive]:
            if handle is not None:
                handle.discard()
        raise
    for sheet in sheets.values():
        sheet.close()
    if archive is None:
        name = XLSX_NAME if fmt == ExportFormat.XLSX else CSV_NAME
        return BuildResult(os.path.join(workdir, name), f"{stem}.{EXTENSIONS[fmt]}")
    for name in sheets:
        archive.add_file(os.path.join(workdir, name), name)
    archive.close()
    return BuildResult(os.path.join(workdir, "export.zip"), f"{stem}.zip", archive.omissions, archive.entries)
