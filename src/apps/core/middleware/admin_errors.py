"""Admin error pages a signed-in admin can screenshot: the I2G Admin layout, an error ID and the traceback.

With ``DEBUG`` off, an unhandled exception in an admin view gives only a bare "Server Error (500)" page, and a
screenshot of it says nothing. ``AdminErrorPageMiddleware`` answers such an exception, for an active staff member on
an admin path only, with a 500 page inside the admin layout that shows an error ID (also in the log line), the
request method and path, the exception type and message, and the traceback. Everyone else, every other path and
``DEBUG`` (Django's own technical page) keep Django's handling unchanged.

What the page shows is cut down to what a traceback names: file, line, function and source line of each frame,
for the exception and the ones chained to it. No local variables, request data (GET, POST, cookies, headers) or
settings are shown, so nothing Django's ``SafeExceptionReporterFilter`` would have to cleanse reaches the page. The
path is shown without its query string.

If anything here fails (the database is down, so the user or the admin sidebar cannot load), the middleware steps
aside and Django answers as before; it never raises a second error.
"""

import logging
import secrets
import traceback

from django.conf import settings
from django.contrib import admin
from django.core import signals
from django.core.exceptions import BadRequest, PermissionDenied, SuspiciousOperation
from django.http import Http404
from django.http.multipartparser import MultiPartParserError
from django.shortcuts import render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

# Django logs unhandled request exceptions on this logger; the admin page keeps doing so, with the error ID.
request_logger = logging.getLogger("django.request")
logger = logging.getLogger(__name__)

ERROR_TEMPLATE = "core/admin_error.html"
# Exceptions Django turns into a 404, 403 or 400 itself (django.core.handlers.exception.response_for_exception).
_DJANGO_HANDLED = (Http404, PermissionDenied, MultiPartParserError, BadRequest, SuspiciousOperation)


def admin_url_prefix():
    """The admin site's URL prefix, e.g. ``/admin/``."""
    return reverse("admin:index")


def is_admin_viewer(request):
    """Whether this request is an active staff member's, on an admin path: the only one shown error details.

    Reading ``request.user`` may hit the session store and the database; a failure there counts as "no".
    """
    try:
        if not request.path.startswith(admin_url_prefix()):
            return False
        user = getattr(request, "user", None)
        return bool(user is not None and user.is_authenticated and user.is_active and user.is_staff)
    except Exception:  # noqa: BLE001 - deciding must never raise; no means Django's own page
        return False


def new_error_id():
    """A short, random ID to match a screenshot to its log line, e.g. ``E-7K2Q9XWM4R``."""
    alphabet = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"  # no 0/O or 1/I, so it can be read off a screenshot
    return "E-" + "".join(secrets.choice(alphabet) for _ in range(10))


def traceback_text(exc):
    """The exception's traceback as Python prints it, chained exceptions included, without local variables."""
    return "".join(traceback.TracebackException.from_exception(exc, capture_locals=False).format())


def exception_summary(exc):
    """``module.ExceptionType`` and the exception's message."""
    exc_type = type(exc)
    module = exc_type.__module__
    name = exc_type.__qualname__ if module in ("builtins", "__main__") else f"{module}.{exc_type.__qualname__}"
    return name, str(exc)


def back_url(request):
    """The referring page, when it is on this site (a link back must not lead anywhere else), else None."""
    referer = request.META.get("HTTP_REFERER", "")
    allowed = url_has_allowed_host_and_scheme(
        referer, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    )
    return referer if referer and allowed else None


def render_admin_error(request, *, status, heading, message, exc, error_id=None, show_traceback=False):
    """Render the admin error page, or return None if it cannot be rendered (the caller then falls back)."""
    try:
        exc_type, exc_message = exception_summary(exc)
        context = {
            **admin.site.each_context(request),
            "title": heading,
            "status_code": status,
            "message": message,
            "error_id": error_id,
            "method": request.method,
            "path": request.path,
            "exception_type": exc_type,
            "exception_message": exc_message,
            "traceback": traceback_text(exc) if show_traceback else "",
            "admin_home_url": admin_url_prefix(),
            "back_url": back_url(request),
        }
        return render(request, ERROR_TEMPLATE, context, status=status)
    except Exception:  # noqa: BLE001 - a failing error page must not replace the original error
        logger.warning("Could not render the admin error page; falling back to Django's page.", exc_info=True)
        return None


class AdminErrorPageMiddleware:
    """Answer an admin view's unhandled exception with the in-layout error page, for active staff only."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        if settings.DEBUG or isinstance(exception, _DJANGO_HANDLED) or not is_admin_viewer(request):
            return None
        error_id = new_error_id()
        response = render_admin_error(
            request,
            status=500,
            heading="Server error",
            message="Something went wrong while handling this request. Send this page (or a screenshot of it) to the developers.",
            exc=exception,
            error_id=error_id,
            show_traceback=True,
        )
        if response is None:
            return None
        # What Django does for an exception it answers itself: tell receivers (error reporters), then log it once,
        # with its stack, on django.request.
        signals.got_request_exception.send(sender=None, request=request)
        request_logger.error(
            "Internal Server Error: %s (error ID %s, %s)",
            request.path,
            error_id,
            request.method,
            exc_info=(type(exception), exception, exception.__traceback__),
            extra={"status_code": 500, "request": request, "error_id": error_id},
        )
        return response
