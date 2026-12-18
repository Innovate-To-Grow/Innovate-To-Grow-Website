"""The answers document stored on responses and revisions: ``{"format": 1, "items": [entry, ...]}``."""

from apps.dynamic_forms.services.schema import is_question

from .display import display_value
from .snapshot import snapshot_answer

SNAPSHOT_FORMAT = 1
GUEST_LABEL = "Guest"
FILE_META_KEYS = ("upload_id", "name", "size", "content_type")


def build_snapshot_document(entries) -> dict:
    """Wrap snapshot entries (from snapshot_answer) in the versioned document."""
    return {"format": SNAPSHOT_FORMAT, "items": [dict(entry) for entry in entries]}


def empty_snapshot_document() -> dict:
    return build_snapshot_document([])


def build_answers_snapshot(items, values: dict, extras: dict | None = None) -> dict:
    """The full document for a submission: one entry per question item, in form order; layout items are skipped.

    ``values`` maps item ids to normalized values (or NormalizedAnswer, or None for unanswered);
    ``extras`` maps item ids to snapshot_answer keyword extras (verified/verification/files/source).
    """
    extras = extras or {}
    entries = []
    for item in items or []:
        if not is_question(item):
            continue
        value = values.get(item["id"])
        entries.append(snapshot_answer(item, value, **extras.get(item["id"], {})))
    return build_snapshot_document(entries)


def document_entries(document) -> list[dict]:
    """The entries of a stored document; anything malformed yields an empty list."""
    if not isinstance(document, dict):
        return []
    entries = document.get("items")
    if not isinstance(entries, list):
        return []
    return [entry for entry in entries if isinstance(entry, dict) and isinstance(entry.get("id"), str)]


def entries_by_id(document) -> dict[str, dict]:
    return {entry["id"]: entry for entry in document_entries(document)}


def snapshot_files(document) -> dict[str, list[dict]]:
    """``{item id: [{"upload_id", "name", "size", "content_type"}, ...]}`` for answered file-upload entries.

    Only the files of the current snapshot: uploads replaced in a respondent edit are not referenced here."""
    files = {}
    for entry in document_entries(document):
        if entry.get("type") != "file_upload" or entry.get("value") is None:
            continue
        stored = entry.get("files") if isinstance(entry.get("files"), list) else []
        files[entry["id"]] = [
            {key: meta.get(key) for key in FILE_META_KEYS}
            for meta in stored
            if isinstance(meta, dict) and meta.get("upload_id")
        ]
    return files


def snapshot_upload_ids(document) -> set[str]:
    """Ids of the uploads the current snapshot references (by its file metadata, else by the stored value)."""
    ids = set()
    for entry in document_entries(document):
        if entry.get("type") != "file_upload" or entry.get("value") is None:
            continue
        stored = entry.get("files")
        if isinstance(stored, list):
            ids |= {str(meta.get("upload_id")) for meta in stored if isinstance(meta, dict) and meta.get("upload_id")}
        elif isinstance(entry.get("value"), list):
            ids |= {str(value) for value in entry["value"] if value}
    return ids


def answers_from_document(document) -> dict:
    """``{item id: stored value}`` for answered entries (the SPA's answer encoding for user-input questions)."""
    return {entry["id"]: entry.get("value") for entry in document_entries(document) if entry.get("value") is not None}


def respondent_name(document, default: str = GUEST_LABEL) -> str:
    """The first full-name answer, else the first first-name + last-name answers, else ``default``."""
    entries = document_entries(document)
    for entry in entries:
        if entry.get("type") == "full_name" and entry.get("value") is not None:
            name = display_value(entry).strip()
            if name:
                return name
    parts = {}
    for entry in entries:
        if entry.get("type") in ("first_name", "last_name") and entry.get("value") is not None:
            parts.setdefault(entry["type"], display_value(entry).strip())
    name = " ".join(part for part in (parts.get("first_name"), parts.get("last_name")) if part)
    return name or default


def search_text(document) -> str:
    """Every answer's display text on its own line (for admin search)."""
    return "\n".join(text for text in (display_value(entry) for entry in document_entries(document)) if text)
