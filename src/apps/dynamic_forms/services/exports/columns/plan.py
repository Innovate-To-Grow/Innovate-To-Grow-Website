"""The column plan of a spreadsheet export and the row of one response.

Answer values always come from the response's stored snapshot (``services.answers.export_cells``), never from the
current questions or the member's current profile. File questions list one entry per line: the archive path of each
file in a ZIP export (or "[omitted: <reason>]"), the file name in a CSV/XLSX-only export.
"""

from dataclasses import dataclass

from apps.dynamic_forms.models import DynamicFormVersion
from apps.dynamic_forms.services.answers import entries_by_id, export_cells
from apps.dynamic_forms.services.schema import compatible_type_group

from ..writers.attachments import entry_files
from ..writers.sheets import column_width
from .fixed import FIXED_HEADERS, FIXED_WIDTHS, fixed_values
from .keys import AnswerKey, answer_keys

SUFFIX_HEADERS = {"first": "First", "middle": "Middle", "last": "Last", "verified": "verified"}
FILE_SEPARATOR = "\n"
FILE_GROUP = "file"


def _file_text(entry: dict, file_cells: dict | None) -> str:
    texts = []
    for file in entry_files(entry):
        upload_id = str(file.get("upload_id") or "")
        name = str(file.get("name") or "file")
        texts.append(file_cells.get(upload_id, name) if file_cells is not None else name)
    return FILE_SEPARATOR.join(texts)


def _key_values(key: AnswerKey, entry: dict | None, file_cells) -> list:
    if entry is None or compatible_type_group(entry.get("type")) != key.group:
        return [""] * len(key.suffixes)
    if key.group == FILE_GROUP:
        return [_file_text(entry, file_cells) if entry.get("value") is not None else ""]
    cells = dict(export_cells(entry))
    return [cells.get(suffix, "") for suffix in key.suffixes]


@dataclass(frozen=True)
class ColumnPlan:
    keys: tuple[AnswerKey, ...]

    @property
    def headers(self) -> list[str]:
        headers = list(FIXED_HEADERS)
        for key in self.keys:
            headers += [
                key.header if not suffix else f"{key.header} — {SUFFIX_HEADERS[suffix]}" for suffix in key.suffixes
            ]
        return headers

    @property
    def widths(self) -> list[int]:
        return [*FIXED_WIDTHS, *(column_width(header) for header in self.headers[len(FIXED_HEADERS) :])]

    def row(self, response, version_number, file_cells: dict | None = None) -> list:
        values = fixed_values(response, version_number)
        entries = entries_by_id(response.answers)
        for key in self.keys:
            values += _key_values(key, entries.get(key.item_id), file_cells)
        return values


def _items(schema) -> list:
    items = schema.get("items") if isinstance(schema, dict) else None
    return items if isinstance(items, list) else []


def plan_columns(form, version_ids) -> ColumnPlan:
    """The plan for responses of ``form`` submitted on the versions ``version_ids``."""
    versions = DynamicFormVersion.objects.filter(form_id=form.pk, pk__in=list(version_ids)).values_list(
        "number", "schema"
    )
    published = DynamicFormVersion.objects.filter(pk=form.published_version_id).values_list("schema", flat=True)
    keys = answer_keys(
        [(number, _items(schema)) for number, schema in versions],
        draft_items=_items(form.draft_schema),
        published_items=_items(published.first()),
        reserved=FIXED_HEADERS,
    )
    return ColumnPlan(tuple(keys))
