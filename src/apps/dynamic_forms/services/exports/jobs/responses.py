"""The frozen selection of an export, read back in submission-number order, a small chunk at a time.

Only the ids frozen at request time are read, and only while they are still submitted responses of the export's
form: a response created after the request is never included, one deleted since then is skipped.
"""

import uuid
from dataclasses import dataclass, field

from apps.dynamic_forms.constants import ResponseStatus
from apps.dynamic_forms.models import DynamicFormResponse, DynamicFormUpload, DynamicFormVersion

from .errors import SelectionChanged

ID_CHUNK = 500
ROW_CHUNK = 100


def _chunks(values: list, size: int):
    for start in range(0, len(values), size):
        yield values[start : start + size]


def frozen_ids(export) -> list[uuid.UUID]:
    """The export's stored response ids (valid UUIDs only, duplicates dropped, stored order kept)."""
    ids, seen = [], set()
    for value in export.response_ids if isinstance(export.response_ids, list) else []:
        try:
            parsed = uuid.UUID(str(value))
        except ValueError:
            continue
        if parsed not in seen:
            seen.add(parsed)
            ids.append(parsed)
    return ids


@dataclass
class Selection:
    ordered_ids: list = field(default_factory=list)
    version_ids: set = field(default_factory=set)
    version_numbers: dict = field(default_factory=dict)

    @property
    def total(self) -> int:
        return len(self.ordered_ids)


def _submitted(export):
    return DynamicFormResponse.objects.filter(form_id=export.form_id, status=ResponseStatus.SUBMITTED)


def load_selection(export) -> Selection:
    """The responses still exportable, ordered by number, with the versions they were submitted on."""
    rows = []
    for chunk in _chunks(frozen_ids(export), ID_CHUNK):
        rows.extend(_submitted(export).filter(pk__in=chunk).values_list("pk", "number", "version_id"))
    rows.sort(key=lambda row: (row[1] is None, row[1] or 0, str(row[0])))
    version_ids = {row[2] for row in rows}
    numbers = dict(DynamicFormVersion.objects.filter(pk__in=version_ids).values_list("pk", "number"))
    return Selection([row[0] for row in rows], version_ids, numbers)


def _uploads_by_response(response_ids) -> dict:
    grouped: dict = {}
    for upload in DynamicFormUpload.objects.filter(response_id__in=response_ids):
        grouped.setdefault(upload.response_id, {})[str(upload.pk)] = upload
    return grouped


def iter_responses(export, selection: Selection, *, with_uploads: bool = False, chunk_size: int = ROW_CHUNK):
    """Yield ``(response, {upload id: upload})`` in selection order; uploads are loaded only when asked for."""
    for chunk in _chunks(selection.ordered_ids, chunk_size):
        found = {response.pk: response for response in _submitted(export).filter(pk__in=chunk)}
        uploads = _uploads_by_response(list(found)) if with_uploads else {}
        for pk in chunk:
            if pk in found:
                if found[pk].version_id not in selection.version_ids:
                    raise SelectionChanged
                yield found[pk], uploads.get(pk, {})
