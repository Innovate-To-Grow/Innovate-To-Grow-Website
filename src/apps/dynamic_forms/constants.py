"""Choices and limits shared by every part of the dynamic forms app (models, services, admin, API, exports).

Stored values are the first element of each choice; compare against the enum members (``LifecycleState.PUBLISHED``),
which are plain strings.
"""

import re
from datetime import timedelta

from django.db import models


class LifecycleState(models.TextChoices):
    """The stored state of a form. What respondents see is ``services.lifecycle.status.effective_status``."""

    DRAFT = "draft", "Draft"
    PUBLISHED = "published", "Published"
    CLOSED = "closed", "Closed"
    ARCHIVED = "archived", "Archived"


class FormStatus(models.TextChoices):
    """The effective status shown to admins and respondents (derived, never stored)."""

    DRAFT = "draft", "Draft"
    SCHEDULED = "scheduled", "Scheduled"
    OPEN = "open", "Open"
    CLOSED = "closed", "Closed"
    ARCHIVED = "archived", "Archived"


class StatusReason(models.TextChoices):
    NONE = "", "Open"
    ARCHIVED = "archived", "Archived"
    UNPUBLISHED = "unpublished", "Not published"
    MANUAL = "manual", "Closed manually"
    NOT_OPEN = "not_open", "Not open yet"
    DEADLINE = "deadline", "Closing date passed"
    CAPACITY = "capacity", "Response limit reached"


class AccessMode(models.TextChoices):
    PUBLIC = "public", "Public"
    LOGIN_REQUIRED = "login_required", "Login required"
    RESTRICTED = "restricted", "Restricted (verified email domain)"


# Access modes in which a respondent is always a signed-in member (account-linked fields, one per account, drafts).
MEMBER_ACCESS_MODES = (AccessMode.LOGIN_REQUIRED, AccessMode.RESTRICTED)


class ResponseStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    SUBMITTED = "submitted", "Submitted"


class SourceKind(models.TextChoices):
    PAGE = "page", "CMS page"
    STANDALONE = "standalone", "Standalone page"


class EditorKind(models.TextChoices):
    RESPONDENT = "respondent", "Respondent"
    ADMIN = "admin", "Admin"


class UploadStatus(models.TextChoices):
    TEMPORARY = "temporary", "Temporary"
    ATTACHED = "attached", "Attached"
    REJECTED = "rejected", "Rejected"


class ScanStatus(models.TextChoices):
    NOT_SCANNED = "not_scanned", "Not scanned"
    PENDING = "pending", "Pending"
    CLEAN = "clean", "Clean"
    QUARANTINED = "quarantined", "Quarantined"


class ExportFormat(models.TextChoices):
    CSV = "csv", "CSV"
    XLSX = "xlsx", "Excel workbook (XLSX)"
    ATTACHMENTS_ZIP = "attachments_zip", "Attachments (ZIP)"
    COMPLETE_ZIP = "complete_zip", "Complete archive (ZIP)"


class ExportScope(models.TextChoices):
    ALL = "all", "All responses"
    SELECTED = "selected", "Selected responses"
    FILTERED = "filtered", "Filtered responses"


class ExportStatus(models.TextChoices):
    QUEUED = "queued", "Queued"
    RUNNING = "running", "Running"
    COMPLETED = "completed", "Completed"
    FAILED = "failed", "Failed"
    EXPIRED = "expired", "Expired"


class AuditAction(models.TextChoices):
    FORM_CREATED = "form_created", "Form created"
    FORM_UPDATED = "form_updated", "Form updated"
    FORM_PUBLISHED = "form_published", "Form published"
    FORM_SCHEDULED = "form_scheduled", "Form scheduled"
    FORM_CLOSED = "form_closed", "Form closed"
    FORM_REOPENED = "form_reopened", "Form reopened"
    FORM_ARCHIVED = "form_archived", "Form archived"
    FORM_UNARCHIVED = "form_unarchived", "Form unarchived"
    FORM_DUPLICATED = "form_duplicated", "Form duplicated"
    FORM_DELETED = "form_deleted", "Form deleted"
    FORM_IMPORTED = "form_imported", "Form imported"
    GRANT_ADDED = "grant_added", "Access granted"
    GRANT_CHANGED = "grant_changed", "Access changed"
    GRANT_REMOVED = "grant_removed", "Access removed"
    RESPONSE_REVIEWED = "response_reviewed", "Response review changed"
    RESPONSE_NOTES_CHANGED = "response_notes_changed", "Response notes changed"
    RESPONSE_EDITED = "response_edited", "Response edited"
    RESPONSE_DELETED = "response_deleted", "Response deleted"
    EXPORT_REQUESTED = "export_requested", "Export requested"
    EXPORT_DOWNLOADED = "export_downloaded", "Export downloaded"
    EXPORT_DELETED = "export_deleted", "Export deleted"
    ATTACHMENT_DOWNLOADED = "attachment_downloaded", "Attachment downloaded"
    UPLOAD_QUARANTINED = "upload_quarantined", "Upload quarantined"
    UPLOAD_RELEASED = "upload_released", "Upload released"


# Per-form capabilities an Admin can hold through a DynamicFormGrant (``access.py``). The creator gets all of them.
CAPABILITIES = (
    "edit",
    "publish",
    "view_responses",
    "review_responses",
    "export_responses",
    "download_files",
    "delete_responses",
    "manage_access",
)
CAPABILITY_LABELS = {
    "edit": "Edit questions and settings",
    "publish": "Publish, schedule, close, reopen and archive",
    "view_responses": "View responses",
    "review_responses": "Review responses and quarantine files",
    "export_responses": "Export responses",
    "download_files": "Download attachments",
    "delete_responses": "Delete responses",
    "manage_access": "Manage access and delete the form",
}

# Layout items never produce answers or export columns (section 3.1 of the design).
LAYOUT_TYPES = frozenset({"section", "page_break", "heading", "description", "divider"})

# The CMS block type that places a form on a page; its data holds ``form_slug``.
BLOCK_TYPE = "dynamic_form"

# Form identity and text limits.
SLUG_MAX_LENGTH = 80
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SLUG_MESSAGE = "Use lower-case letters, numbers and single hyphens only (for example 'project-proposal')."
TITLE_MAX_LENGTH = 200
DESCRIPTION_MAX_LENGTH = 5000
CLOSED_MESSAGE_MAX_LENGTH = 2000
MAX_EMAIL_DOMAINS = 20
DOMAIN_RE = re.compile(r"^(?=.{1,253}$)(?!-)[a-z0-9-]{1,63}(?<!-)(?:\.(?!-)[a-z0-9-]{1,63}(?<!-))+$")

# Portable form files (``services.lifecycle.portable``).
PORTABLE_FORMAT = "i2g-dynamic-form"
PORTABLE_VERSION = 1

# Retention (design section 11). Submitted responses and their attachments are never deleted automatically.
TEMPORARY_UPLOAD_TTL = timedelta(hours=24)
EXPORT_FILE_TTL = timedelta(days=7)
EXPORT_ROW_RETENTION = timedelta(days=90)
RESPONSE_DRAFT_RETENTION = timedelta(days=90)
CLOSED_FORM_DRAFT_GRACE = timedelta(days=30)
AUDIT_RETENTION = timedelta(days=730)

# Guest abuse controls (design section 11): per principal, never keyed on IP (the campus shares one address).
GUEST_UPLOADS_PER_HOUR = 20
GUEST_UPLOAD_BYTES_PER_DAY = 200 * 1024 * 1024
FORM_TEMPORARY_UPLOADS_PER_HOUR = 2000
FORM_TEMPORARY_BYTES_PER_HOUR = 10 * 1024 * 1024 * 1024
# Flood ceilings per form per client source (keyed hash of the client IP). A guest principal is a browser session that
# costs nothing to replace, so these keep one source from using up the per-form allowance. They are set far above a
# campus burst (the campus shares one address) and stay a fraction of the per-form caps.
FORM_UPLOADS_PER_SOURCE_PER_HOUR = 500
FORM_UPLOAD_BYTES_PER_SOURCE_PER_HOUR = 2 * 1024 * 1024 * 1024
