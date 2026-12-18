"""Spreadsheet cells for one snapshot entry.

``export_cells(snapshot)`` returns ``[(column_suffix, value), ...]``. The suffix list depends only on the type
(``export_suffixes``), so an unanswered question yields the same columns with blank values. Values are literal
data: the CSV/XLSX writers must still neutralize formula prefixes. Numbers stay numeric; phone numbers are text.
"""

from apps.dynamic_forms.services.schema import LAYOUT_TYPES, format_us_phone

from .display import display_value, local_datetime_text

EXPORT_SEPARATOR = "; "
EXPORT_SUFFIXES = {
    "full_name": ("first", "middle", "last"),
    "email": ("", "verified"),
    "phone": ("", "verified"),
}
SUFFIX_LABELS = {"": "", "first": "First name", "middle": "Middle name", "last": "Last name", "verified": "Verified"}
OMITTED_SUFFIX = " (not included)"


def export_suffixes(type_: str) -> tuple[str, ...]:
    """Column suffixes for a question type ("" is the main column); layout types have none."""
    if type_ in LAYOUT_TYPES:
        return ()
    return EXPORT_SUFFIXES.get(type_, ("",))


def _yes_no(flag) -> str:
    return "Yes" if flag else "No"


def _full_name(snapshot: dict, value, file_paths) -> list[tuple]:
    return [(part, str(value.get(part) or "")) for part in ("first", "middle", "last")]


def _contact(snapshot: dict, value, file_paths) -> list[tuple]:
    text = format_us_phone(value) if snapshot.get("type") == "phone" else str(value)
    return [("", text), ("verified", _yes_no(snapshot.get("verified")))]


def _choice(snapshot: dict, value, file_paths) -> list[tuple]:
    labels = snapshot.get("labels")
    if not isinstance(labels, list) or not labels:
        labels = value if isinstance(value, list) else [value]
    return [("", EXPORT_SEPARATOR.join(str(label) for label in labels))]


def _number(snapshot: dict, value, file_paths) -> list[tuple]:
    return [("", value)]


def _bool(snapshot: dict, value, file_paths) -> list[tuple]:
    return [("", _yes_no(value is True))]


def _datetime(snapshot: dict, value, file_paths) -> list[tuple]:
    return [("", local_datetime_text(value))]


def _files(snapshot: dict, value, file_paths) -> list[tuple]:
    entries = []
    for file in snapshot.get("files") or []:
        name = str(file.get("name") or "")
        if file_paths is None:
            entries.append(name)
        else:
            path = file_paths.get(str(file.get("upload_id")))
            entries.append(path if path else f"{name}{OMITTED_SUFFIX}")
    return [("", EXPORT_SEPARATOR.join(entries))]


def _display(snapshot: dict, value, file_paths) -> list[tuple]:
    return [("", display_value(snapshot))]


_CELLS = {
    "full_name": _full_name,
    "email": _contact,
    "phone": _contact,
    "single_choice": _choice,
    "dropdown": _choice,
    "checkboxes": _choice,
    "number": _number,
    "rating": _number,
    "linear_scale": _number,
    "yes_no": _bool,
    "consent": _bool,
    "datetime": _datetime,
    "file_upload": _files,
}


def export_cells(snapshot: dict, *, file_paths: dict[str, str] | None = None) -> list[tuple[str, object]]:
    """Cells for one snapshot entry.

    ``file_paths`` maps upload ids to relative archive paths ("Attachments/0001_Jane_Doe/Proposal.pdf"); when
    given, files missing from it (quarantined, missing, not permitted) are written as "<name> (not included)".
    Without it, file cells list the original file names.
    """
    type_ = snapshot.get("type")
    suffixes = export_suffixes(type_)
    value = snapshot.get("value")
    if not suffixes:
        return []
    if value is None:
        return [(suffix, "") for suffix in suffixes]
    builder = _CELLS.get(type_, _display)
    try:
        return builder(snapshot, value, file_paths)
    except (ArithmeticError, AttributeError, TypeError, ValueError):
        text = display_value(snapshot)  # malformed historic data: keep it readable in the first column
        return [(suffix, text if index == 0 else "") for index, suffix in enumerate(suffixes)]
