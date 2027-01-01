"""Private respondent uploads (DESIGN 5.6 and 8): temporary files bound to (form, version, question, principal),
attached at submit, read only by admins with ``download_files`` and never while quarantined.

The package holds only subpackages (``intake``, ``access``), so the upkeep can add its own next to them.
"""

from .access.binding import attach_uploads, usable_uploads
from .access.download import can_download, get_upload, open_upload_for_download
from .intake.store import create_upload, delete_upload, upload_body

__all__ = [
    "attach_uploads",
    "can_download",
    "create_upload",
    "delete_upload",
    "get_upload",
    "open_upload_for_download",
    "upload_body",
    "usable_uploads",
]
