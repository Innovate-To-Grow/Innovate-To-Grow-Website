"""Safe names for export files and archive entries.

Every name is ASCII and built from an allowlist, so an archive entry can never escape its folder: no separators,
no "." / ".." components, no leading dot, no drive letters. Respondent file names keep their words and extension;
repeated names in one folder become "Name (2).pdf", "Name (3).pdf" (compared case-insensitively, as Windows and macOS
do).
"""

import re
import unicodedata

ATTACHMENTS_DIR = "Attachments"
GUEST_FOLDER = "Guest"
DEFAULT_STEM = "Form-Responses"
MAX_FOLDER_CHARS = 60
MAX_FILE_STEM_CHARS = 80
MAX_TITLE_CHARS = 80

_WORD_RE = re.compile(r"[A-Za-z0-9]+")
_FOLDER_UNSAFE_RE = re.compile(r"[^A-Za-z0-9_-]+")
_FILE_UNSAFE_RE = re.compile(r"[^A-Za-z0-9._() -]+")
_EXTENSION_RE = re.compile(r"[a-z0-9]{1,10}")
_SEPARATORS_RE = re.compile(r"[\\/]")
# Stored file types (``DynamicFormUpload.extension``) whose files respondents name with another spelling as well.
_EXTENSION_ALIASES = {"jpeg": ("jpeg", "jpg")}
_RESERVED_STEMS = frozenset(
    {"con", "prn", "aux", "nul", *(f"com{n}" for n in range(1, 10)), *(f"lpt{n}" for n in range(1, 10))}
)


def ascii_text(value) -> str:
    """``value`` folded to ASCII ("Zoë" -> "Zoe"); characters without an ASCII form are dropped."""
    normalized = unicodedata.normalize("NFKD", str(value or ""))
    return normalized.encode("ascii", "ignore").decode("ascii")


def title_stem(title) -> str:
    """The form title as ASCII words joined by "-" ("Project Proposal 2026" -> "Project-Proposal-2026")."""
    stem = "-".join(_WORD_RE.findall(ascii_text(title)))[:MAX_TITLE_CHARS].strip("-")
    return stem or DEFAULT_STEM


def export_file_stem(title, local_date) -> str:
    """``<Title-words>-YYYY-MM-DD``: the download name without its extension."""
    return f"{title_stem(title)}-{local_date:%Y-%m-%d}"


def folder_name(number, label) -> str:
    """One response's folder: ``0001_John_Smith`` (``0001_Guest`` without a usable name), at most 60 characters."""
    prefix = f"{number:04d}" if isinstance(number, int) and number >= 0 else "0000"
    words = _FOLDER_UNSAFE_RE.sub("_", ascii_text(label).strip())
    words = re.sub(r"_{2,}", "_", words).strip("_-") or GUEST_FOLDER
    return f"{prefix}_{words}"[:MAX_FOLDER_CHARS].rstrip("_-")


def _split_extension(name: str, expected: str) -> tuple[str, str]:
    stem, dot, extension = name.rpartition(".")
    extension = extension.lower()
    if not dot:
        return name, expected
    if expected:
        if extension in _EXTENSION_ALIASES.get(expected, (expected,)):
            return stem, extension  # "photo.JPG" stored as jpeg -> "photo.jpg"
        return name, expected  # "report.final" stored as pdf -> "report.final.pdf"
    if _EXTENSION_RE.fullmatch(extension):
        return stem, extension
    return name, ""


def file_name(original, extension="") -> str:
    """A safe display name for a respondent file, ending in the stored ``extension`` (or a spelling of it the
    respondent typed, "jpg" for jpeg) when there is one."""
    expected = str(extension or "").lower()
    expected = expected if _EXTENSION_RE.fullmatch(expected) else ""
    base = _SEPARATORS_RE.split(str(original or ""))[-1]
    base = _FILE_UNSAFE_RE.sub("_", ascii_text(base))
    # The extension is split off before leading dots go, so ".pdf" (a name with no ASCII stem) becomes "file.pdf".
    base = re.sub(r"\s+", " ", re.sub(r"_{2,}", "_", base)).strip(" _-").rstrip(".")
    stem, extension = _split_extension(base, expected)
    stem = stem[:MAX_FILE_STEM_CHARS].strip(" ._-") or "file"
    if stem.lower() in _RESERVED_STEMS:
        stem = f"_{stem}"
    return f"{stem}.{extension}" if extension else stem


def unique_name(name: str, used: set) -> str:
    """``name``, or ``Name (2).ext``, ``Name (3).ext``... not yet in ``used`` (lower-cased); records the result."""
    stem, dot, extension = name.rpartition(".")
    if not dot:
        stem, extension = name, ""
    candidate, counter = name, 1
    while candidate.lower() in used:
        counter += 1
        candidate = f"{stem} ({counter}).{extension}" if extension else f"{stem} ({counter})"
    used.add(candidate.lower())
    return candidate


def is_safe_entry(path: str) -> bool:
    """Whether an archive entry name is relative, uses "/" only and has no empty, "." or ".." component."""
    if not path or path.startswith("/") or "\\" in path or ":" in path:
        return False
    return all(part not in ("", ".", "..") and not part.startswith(".") for part in path.split("/"))
