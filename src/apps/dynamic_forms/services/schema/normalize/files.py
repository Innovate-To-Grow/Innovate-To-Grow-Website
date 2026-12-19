"""File upload answers: a list of upload ids. Ownership, status and limits of the uploads are checked by the
submission layer against the DynamicFormUpload rows."""

import uuid

from ..common.errors import InvalidValue


def normalize_file_upload(raw, config: dict) -> list[str] | None:
    if not isinstance(raw, list) or not all(isinstance(value, str) for value in raw):
        raise InvalidValue("Upload files using the form.")
    try:
        upload_ids = [str(uuid.UUID(value)) for value in raw]
    except ValueError:
        raise InvalidValue("One of the attached files is not valid. Remove it and upload it again.") from None
    if len(set(upload_ids)) != len(upload_ids):
        raise InvalidValue("Each file can be attached only once.")
    max_files = config.get("max_files") or 1
    if len(upload_ids) > max_files:
        raise InvalidValue("Attach only one file." if max_files == 1 else f"Attach no more than {max_files} files.")
    return upload_ids
