"""Who may request, run and download an export: checked at request time, again when the export runs, and again
at download. Every format needs ``view_responses`` and ``export_responses`` (exporting answers is a way of viewing
them); archives with files also need ``download_files``."""

from django.core.exceptions import PermissionDenied
from django.utils import timezone

from apps.dynamic_forms.access import form_capabilities, forms_with_capability
from apps.dynamic_forms.constants import ExportFormat, ExportStatus

ZIP_FORMATS = frozenset({ExportFormat.ATTACHMENTS_ZIP, ExportFormat.COMPLETE_ZIP})
EXPORT_DENIED = "You do not have permission to export responses of this form."
FILES_DENIED = "Exporting attachments also needs the Download attachments permission on this form."


class ExportNotFound(Exception):
    """The export does not exist or belongs to someone else (answered as 404)."""


class ExportNotReady(Exception):
    """The export has not completed (answered as 409)."""


class ExportGone(Exception):
    """The export expired or its file is missing (answered as 410)."""


BASE_CAPABILITIES = ("view_responses", "export_responses")


def required_capabilities(fmt: str) -> tuple[str, ...]:
    return (*BASE_CAPABILITIES, "download_files") if fmt in ZIP_FORMATS else BASE_CAPABILITIES


def can_export_any(user, form) -> bool:
    """Whether ``user`` may export ``form``'s responses in at least one format (CSV/Excel)."""
    if user is None or form is None:
        return False
    granted = form_capabilities(user, form)
    return all(capability in granted for capability in BASE_CAPABILITIES)


def can_run_export(user, form, fmt: str) -> bool:
    if user is None or form is None:
        return False
    granted = form_capabilities(user, form)
    return all(capability in granted for capability in required_capabilities(fmt))


def exportable_forms(user):
    """QuerySet of the forms whose responses ``user`` may export (``view_responses`` and ``export_responses``)."""
    viewable = forms_with_capability(user, "view_responses").values("pk")
    return forms_with_capability(user, "export_responses").filter(pk__in=viewable)


def require_export_capabilities(user, form, fmt: str) -> None:
    granted = form_capabilities(user, form) if user is not None else frozenset()
    if any(capability not in granted for capability in BASE_CAPABILITIES):
        raise PermissionDenied(EXPORT_DENIED)
    if fmt in ZIP_FORMATS and "download_files" not in granted:
        raise PermissionDenied(FILES_DENIED)


def available_formats(user, form) -> list[tuple[str, str]]:
    """The export formats ``user`` may request for ``form`` (empty without ``view_responses`` and ``export_responses``)."""
    return [(value, label) for value, label in ExportFormat.choices if can_run_export(user, form, value)]


def is_requester(export, user) -> bool:
    return export.requested_by_id is not None and export.requested_by_id == getattr(user, "pk", None)


def is_expired(export, now=None) -> bool:
    now = now or timezone.now()
    return export.status == ExportStatus.EXPIRED or (export.expires_at is not None and export.expires_at <= now)


def check_download(export, user) -> None:
    """Raise unless ``user`` may download ``export`` now: requester only, capabilities still held, completed and
    not expired."""
    if not is_requester(export, user):
        raise ExportNotFound
    require_export_capabilities(user, export.form, export.format)
    if is_expired(export):
        raise ExportGone
    if export.status != ExportStatus.COMPLETED:
        raise ExportNotReady
    if not export.file:
        raise ExportGone


def can_download(export, user) -> bool:
    try:
        check_download(export, user)
    except (ExportNotFound, ExportNotReady, ExportGone, PermissionDenied):
        return False
    return True
