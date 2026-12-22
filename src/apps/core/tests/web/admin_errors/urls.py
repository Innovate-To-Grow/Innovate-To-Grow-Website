"""Test URLconf: the project's URLs plus views that fail, under the admin prefix and outside it."""

from django.core.exceptions import PermissionDenied, SuspiciousOperation
from django.http import Http404
from django.urls import path

from config.routing import urls as project_urls

SECRET_LOCAL_VALUE = "local-password-value-9f3a"  # nosec B105 - a test marker, not a credential


def boom(request):
    password = SECRET_LOCAL_VALUE  # noqa: F841 - a local variable the page must not show
    raise RuntimeError("admin save failed")


def chained(request):
    try:
        raise KeyError("inner cause")
    except KeyError as exc:
        raise ValueError("outer failure") from exc


def not_found(request):
    raise Http404("no such row")


def denied(request):
    raise PermissionDenied("not allowed here")


def suspicious(request):
    raise SuspiciousOperation("too many fields")


urlpatterns = [
    path("admin/test-boom/", boom),
    path("admin/test-chained/", chained),
    path("admin/test-404/", not_found),
    path("admin/test-403/", denied),
    path("admin/test-400/", suspicious),
    path("public-test-boom/", boom),
    path("public-test-403/", denied),
    *project_urls.urlpatterns,
]

handler400 = project_urls.handler400
handler403 = project_urls.handler403
handler404 = project_urls.handler404
