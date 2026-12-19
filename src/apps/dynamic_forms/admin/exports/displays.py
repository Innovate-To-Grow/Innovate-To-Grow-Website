"""What the exports list and detail page show: a live status widget, sizes, scope and selection descriptions.

The status widget carries its status URL; ``static/dynamic_forms/js/exports/status.js`` polls it while the export
is queued or running and reveals the download link once it completes. Nothing here shows answers, respondent file
names or storage keys.
"""

from django.template.defaultfilters import pluralize
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from ...constants import ExportScope, ExportStatus
from ...services.exports.requests import ZIP_FORMATS, progress_percent

URL_PREFIX = "admin:dynamic_forms_dynamicformexport"
ACTIVE = (ExportStatus.QUEUED, ExportStatus.RUNNING)
# Set by ``DynamicFormExportAdmin.get_queryset``: whether the viewer may download attachments of the export's form.
FILES_FLAG = "viewer_can_download_files"
HIDDEN = format_html("{}", " hidden")


def export_url(name: str, export) -> str:
    return reverse(f"{URL_PREFIX}_{name}", args=[export.pk])


def status_text(export) -> str:
    label = export.get_status_display()
    if export.status == ExportStatus.RUNNING:
        return f"{label} — {export.processed} of {export.total} response{pluralize(export.total)}"
    if export.status == ExportStatus.COMPLETED:
        return f"{label} — {export.processed} response{pluralize(export.processed)}"
    if export.status in (ExportStatus.FAILED, ExportStatus.QUEUED) and export.error:
        return f"{label}: {export.error}"  # a failure, or the note of an automatic retry
    return label


def size_text(size) -> str:
    size = int(size or 0)
    if size < 1024:
        return f"{size} byte{pluralize(size)}"
    for unit in ("KB", "MB", "GB"):
        size /= 1024
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}"
    return ""  # pragma: no cover - the loop always returns


def download_allowed(export, now=None) -> bool:
    """Whether the list may offer the download (the download view checks everything again)."""
    now = now or timezone.now()
    if export.status != ExportStatus.COMPLETED or not export.file:
        return False
    if export.expires_at is not None and export.expires_at <= now:
        return False
    return export.format not in ZIP_FORMATS or bool(getattr(export, FILES_FLAG, False))


def status_widget(export):
    allowed = download_allowed(export)
    return format_html(
        '<div class="dynamic-form-export" data-export-status-url="{}" data-status="{}">'
        '<span data-export-status-text aria-live="polite">{}</span>'
        '<progress class="dynamic-form-export__bar" max="100" value="{}" aria-label="Export progress" '
        "data-export-progress{}></progress>"
        '<a class="dynamic-form-export__download" data-export-download href="{}"{}>Download</a>'
        "</div>",
        export_url("status", export),
        export.status,
        status_text(export),
        progress_percent(export),
        "" if export.status in ACTIVE else HIDDEN,
        export_url("download", export) if allowed else "",
        "" if allowed else HIDDEN,
    )


def detail_actions(export) -> dict:
    """The links and buttons under an export's detail page."""
    return {
        "download_url": export_url("download", export) if download_allowed(export) else None,
        "retry_url": export_url("retry", export) if export.status == ExportStatus.FAILED else None,
        "delete_url": export_url("delete", export),
    }


def selection_text(export) -> str:
    count = export.total
    noun = "response" if count == 1 else "responses"
    if export.scope == ExportScope.ALL:
        return f"All {count} submitted {noun}"
    return f"{count} {export.get_scope_display().split()[0].lower()} {noun}"


def omissions_text(export) -> str:
    omissions = export.omissions if isinstance(export.omissions, list) else []
    if not omissions:
        return "None"
    count = len(omissions)
    return f"{count} file{'s' if count != 1 else ''} not included (see Omissions.txt in the archive)"
