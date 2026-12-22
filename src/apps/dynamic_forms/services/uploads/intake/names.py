"""The display name of an uploaded file. It is only ever shown (admin lists, export folders); storage keys are
generated (``storage.upload_path``) and never contain it."""

import unicodedata

MAX_NAME_LENGTH = 120
FALLBACK_STEM = "file"
_PATH_CHARACTERS = frozenset('/\\:*?"<>|')


def _visible(text: str) -> str:
    """Drop control, format (bidi overrides, zero-width) and other non-printing characters and path characters."""
    kept = (char for char in text if unicodedata.category(char)[0] != "C" and char not in _PATH_CHARACTERS)
    return " ".join("".join(kept).split())


def display_name(file_name, extension: str) -> str:
    """A safe display name: NFKC-normalized base name without path or control characters, at most 120 characters,
    ending in ``.<extension>`` (the validated extension, lower-cased)."""
    text = unicodedata.normalize("NFKC", str(file_name or ""))
    base = text.replace("\\", "/").rsplit("/", 1)[-1]
    if "." in base:
        base = base.rsplit(".", 1)[0]
    stem = _visible(base).strip(" .")
    room = MAX_NAME_LENGTH - len(extension) - 1
    stem = stem[:room].rstrip(" .") or FALLBACK_STEM
    return f"{stem}.{extension}"
