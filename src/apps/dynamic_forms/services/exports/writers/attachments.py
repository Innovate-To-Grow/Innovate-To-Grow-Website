"""The ZIP archive of an export: ``Attachments/<0001_Name>/<file>`` entries, spreadsheets and ``Omissions.txt``.

Files are read through the storage API only (never a URL), one at a time, in chunks: each is first copied to a local
temporary file and checked against its stored sha256, so a read that fails half-way never leaves a truncated entry in
the archive. Quarantined, missing and unreadable files are skipped and listed as omissions; their spreadsheet cell
says "[omitted: <reason>]". Every path returned for a spreadsheet cell is the name of an entry actually written.
"""

import hashlib
import shutil
import tempfile
import zipfile

from apps.core.services.background_jobs.errors import is_known_transient
from apps.dynamic_forms.constants import ScanStatus, UploadStatus
from apps.dynamic_forms.services.answers import document_entries

from ..jobs.errors import RetryableExportError
from .naming import ATTACHMENTS_DIR, file_name, folder_name, is_safe_entry, unique_name

CHUNK_SIZE = 1024 * 1024
OMISSIONS_NAME = "Omissions.txt"
QUARANTINED, MISSING, UNREADABLE = "quarantined", "missing", "unreadable"
REASON_HELP = {
    QUARANTINED: "an administrator quarantined the file",
    MISSING: "the stored file could not be found",
    UNREADABLE: "the stored file could not be read or failed its integrity check",
}


def omitted_cell(reason: str) -> str:
    return f"[omitted: {reason}]"


def entry_files(entry: dict) -> list[dict]:
    """The file references (``{"upload_id", "name", ...}``) of one file-upload snapshot entry."""
    if entry.get("value") is None:
        return []
    files = entry.get("files")
    if not isinstance(files, list):
        values = entry.get("value")
        files = [{"upload_id": value} for value in values] if isinstance(values, list) else []
    return [file for file in files if isinstance(file, dict)]


def file_references(answers) -> list[tuple[str, dict]]:
    """``(question id, file reference)`` for every file in a response's answers snapshot, in form order."""
    references = []
    for entry in document_entries(answers):
        if entry.get("type") == "file_upload":
            references.extend((entry["id"], file) for file in entry_files(entry))
    return references


class _Unreadable(Exception):
    pass


class ArchiveWriter:
    def __init__(self, path, workdir):
        self._zip = zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True)
        self._workdir = workdir
        self.entries: list[str] = []
        self.omissions: list[dict] = []
        self._omission_lines: list[str] = []

    def _usable(self, response, upload) -> str:
        if upload is None or upload.response_id != response.pk or upload.form_id != response.form_id:
            return MISSING
        if upload.status != UploadStatus.ATTACHED or not upload.file:
            return MISSING
        if upload.scan_status == ScanStatus.QUARANTINED:
            return QUARANTINED
        return ""

    def _copy_local(self, upload):
        """A local temporary copy of the upload's bytes (sha256 verified), positioned at the start."""
        local = tempfile.TemporaryFile(dir=self._workdir)  # noqa: SIM115 - returned to the caller, who closes it
        digest = hashlib.sha256()
        try:
            with upload.file.storage.open(upload.file.name, "rb") as source:
                while chunk := source.read(CHUNK_SIZE):
                    digest.update(chunk)
                    local.write(chunk)
        except BaseException:
            local.close()
            raise
        if upload.sha256 and digest.hexdigest() != upload.sha256:
            local.close()
            raise _Unreadable
        local.seek(0)
        return local

    def _read(self, upload):
        try:
            return self._copy_local(upload), ""
        except FileNotFoundError:
            return None, MISSING
        except _Unreadable:
            return None, UNREADABLE
        except Exception as exc:  # noqa: BLE001 - storage backends raise many types; temporary ones retry the job.
            if is_known_transient(exc):
                raise RetryableExportError from None
            return None, UNREADABLE

    def _omit(self, response, folder, name, field_id, upload_id, reason) -> str:
        self.omissions.append(
            {
                "submission_id": str(response.pk),
                "number": response.number,
                "field_id": field_id,
                "upload_id": upload_id,
                "reason": reason,
            }
        )
        self._omission_lines.append(f"{folder}: {name} ({reason})")
        return omitted_cell(reason)

    def add_response(self, response, uploads: dict) -> dict[str, str]:
        """Write one response's files; returns ``{upload id: archive path or "[omitted: reason]"}``."""
        folder = folder_name(response.number, response.respondent_label)
        used: set[str] = set()
        cells: dict[str, str] = {}
        for field_id, reference in file_references(response.answers):
            upload_id = str(reference.get("upload_id") or "")
            upload = uploads.get(upload_id)
            name = file_name(
                reference.get("name") or getattr(upload, "original_name", ""), getattr(upload, "extension", "")
            )
            reason = self._usable(response, upload)
            local = None
            if not reason:
                local, reason = self._read(upload)
            if reason:
                cells[upload_id] = self._omit(response, folder, name, field_id, upload_id, reason)
                continue
            with local:
                cells[upload_id] = self._write_entry(f"{ATTACHMENTS_DIR}/{folder}/{unique_name(name, used)}", local)
        return cells

    def _write_entry(self, path: str, source) -> str:
        if not is_safe_entry(path):  # names are built from allowlists: defence in depth
            raise ValueError("Unsafe archive entry name.")
        with self._zip.open(path, "w", force_zip64=True) as target:
            shutil.copyfileobj(source, target, CHUNK_SIZE)
        self.entries.append(path)
        return path

    def add_file(self, local_path, name: str) -> None:
        self._zip.write(local_path, name)
        self.entries.append(name)

    def _omissions_text(self) -> str:
        reasons = sorted({item["reason"] for item in self.omissions})
        lines = ["Some files are not included in this archive.", ""]
        lines += [f"{reason}: {REASON_HELP[reason]}" for reason in reasons]
        return "\r\n".join([*lines, "", *self._omission_lines, ""])

    def discard(self) -> None:
        self._zip.close()

    def close(self) -> None:
        if self.omissions:
            self._zip.writestr(OMISSIONS_NAME, self._omissions_text().encode("utf-8"))
            self.entries.append(OMISSIONS_NAME)
        self._zip.close()
