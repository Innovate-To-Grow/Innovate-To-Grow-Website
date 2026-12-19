"""What a respondent's file really is: the extension decides the claimed type, the bytes must prove it.

PDF, PNG and JPEG are recognised by their signatures. DOCX/XLSX/PPTX are ZIP packages that must start with a local
file header and list ``[Content_Types].xml`` plus their ``word/`` / ``xl/`` / ``ppt/`` parts: only the central
directory is read, nothing is extracted. The directory itself is bounded BEFORE zipfile parses it (zipfile builds one
object per record, so a small file holding hundreds of thousands of empty entries would otherwise cost seconds of
CPU and hundreds of MB), then the entry count and declared sizes are checked. TXT/CSV must be UTF-8 without NUL
bytes. The sniffed MIME type is what gets stored; the client's ``Content-Type`` is ignored.
"""

import codecs
import zipfile

# The extension a respondent's file name may carry -> the file type (``allowed_types`` value) it claims.
EXTENSION_TYPES = {
    "pdf": "pdf",
    "docx": "docx",
    "xlsx": "xlsx",
    "pptx": "pptx",
    "png": "png",
    "jpg": "jpeg",
    "jpeg": "jpeg",
    "txt": "txt",
    "csv": "csv",
}
CONTENT_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "png": "image/png",
    "jpeg": "image/jpeg",
    "txt": "text/plain",
    "csv": "text/csv",
}
SIGNATURES = {"pdf": b"%PDF-", "png": b"\x89PNG\r\n\x1a\n", "jpeg": b"\xff\xd8\xff"}
OOXML_ROOTS = {"docx": "word/", "xlsx": "xl/", "pptx": "ppt/"}
ZIP_SIGNATURE = b"PK\x03\x04"
MAX_ZIP_ENTRIES = 5000
MAX_ZIP_DECLARED_BYTES = 512 * 1024 * 1024
# zipfile reads the end record (after a comment of up to 64 KiB) and then the whole central directory: a budget on
# the bytes it may read refuses an oversized directory before a single entry is parsed. Real Office packages have
# directories of a few hundred KiB at most.
MAX_ZIP_DIRECTORY_BYTES = 1024 * 1024
ZIP_READ_BUDGET = MAX_ZIP_DIRECTORY_BYTES + 128 * 1024


def claimed_type(file_name) -> tuple[str, str] | None:
    """``(extension as typed, lower-cased; file type)`` from the file name, or ``None`` for an unknown extension."""
    name = str(file_name or "")
    if "." not in name:
        return None
    extension = name.rsplit(".", 1)[1].strip().lower()
    file_type = EXTENSION_TYPES.get(extension)
    return (extension, file_type) if file_type else None


def _header(file, size: int = 16) -> bytes:
    file.seek(0)
    try:
        return file.read(size) or b""
    finally:
        file.seek(0)


class _BoundedReader:
    """The uploaded file as zipfile sees it: seekable, but refusing to read more than ``budget`` bytes in total."""

    def __init__(self, file, budget: int):
        self._file = file
        self._left = budget

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            position = self._file.tell()
            self._file.seek(0, 2)
            size = self._file.tell() - position
            self._file.seek(position)
        if size > self._left:
            raise ValueError("The ZIP directory is too large.")
        data = self._file.read(size)
        self._left -= len(data)
        return data

    def seek(self, offset: int, whence: int = 0) -> int:
        return self._file.seek(offset, whence)

    def tell(self) -> int:
        return self._file.tell()

    def seekable(self) -> bool:
        return True


def _is_ooxml(file, file_type: str) -> bool:
    if not _header(file).startswith(ZIP_SIGNATURE):
        return False
    try:
        with zipfile.ZipFile(_BoundedReader(file, ZIP_READ_BUDGET)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ZIP_ENTRIES or sum(entry.file_size for entry in entries) > MAX_ZIP_DECLARED_BYTES:
                return False
            names = {entry.filename for entry in entries}
    except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError, ValueError, EOFError, NotImplementedError):
        return False
    finally:
        file.seek(0)
    root = OOXML_ROOTS[file_type]
    return "[Content_Types].xml" in names and any(name.startswith(root) for name in names)


def _is_utf8_text(file) -> bool:
    decoder = codecs.getincrementaldecoder("utf-8")()
    file.seek(0)
    try:
        for chunk in file.chunks():
            if b"\x00" in chunk:
                return False
            decoder.decode(chunk)
        decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        return False
    finally:
        file.seek(0)
    return True


def content_matches(file, file_type: str) -> bool:
    """Whether the uploaded ``file``'s content is a ``file_type`` file."""
    if file_type in SIGNATURES:
        return _header(file).startswith(SIGNATURES[file_type])
    if file_type in OOXML_ROOTS:
        return _is_ooxml(file, file_type)
    if file_type in ("txt", "csv"):
        return _is_utf8_text(file)
    return False
