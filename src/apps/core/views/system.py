"""System-level public views: robots.txt, landing page, error handlers. The sitemap is CMS content (``apps.cms.views.sitemap``)."""

from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.views import defaults

from apps.core.middleware.admin_errors import is_admin_viewer, render_admin_error

# The site's pages are rendered in the browser from this API, so a search engine renders them only if robots.txt
# lets it fetch the public reads they make. Google and Bing apply the longest matching rule (RFC 9309); the
# narrower Disallow lines still come first, so a crawler that applies the first matching rule reads them the same.
# These open what the public pages read and the final Disallow keeps everything else out.
_ROBOTS_ALLOWED_READS = (
    "/health/",
    "/layout/",
    "/cms/pages/",
    "/cms/homepage/",
    "/cms/embed/",
    # Rich text keeps an iframe only when its host is on this list.
    "/cms/embed-hosts/",
    "/news/",
    "/event/schedule/",
    "/projects/",
    "/media/",
    "/static/",
)
# Under /projects/, only the archive, the all-projects list and project details render public pages.
_ROBOTS_DISALLOWED_READS = (
    "/projects/past-shares/",
    "/projects/past-ai-search/",
    "/projects/past-all/",
    "/projects/past/",
)


def robots_txt(request):
    """Serve robots.txt for search engine crawlers: the public page reads are allowed, nothing else."""
    lines = [
        "User-agent: *",
        *(f"Disallow: {path}" for path in _ROBOTS_DISALLOWED_READS),
        *(f"Allow: {path}" for path in _ROBOTS_ALLOWED_READS),
        "Disallow: /",
        "",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain")


robots_txt.rate_limit_exempt = "A static text file crawlers fetch; refusing it would only make them guess."


def root_index(request):
    """Static landing page"""

    return render(request, "core/index.html", status=200)


root_index.rate_limit_scope = "public-read"


# Paths whose 404 is a page a person reads in the browser; every other path is an API client's.
_HTML_404_PREFIXES = ("/admin/", "/legacy-view/")


# noinspection PyUnusedLocal
def custom_404(request, exception):
    """404 for unknown paths: the admin-themed page inside the admin, JSON like DRF's everywhere else."""
    if request.path.startswith(_HTML_404_PREFIXES):
        return render(request, "core/404.html", status=404)
    return JsonResponse({"detail": "Not found."}, status=404)


def custom_400(request, exception):
    """400: inside the admin layout, with the exception's type and message, for an active staff member on an admin
    path (no traceback: Django logs these as warnings, apps/core/middleware/admin_errors.py); Django's page otherwise."""
    if is_admin_viewer(request):
        response = render_admin_error(
            request, status=400, heading="Bad request", message="The request could not be handled.", exc=exception
        )
        if response is not None:
            return response
    return defaults.bad_request(request, exception)


def custom_403(request, exception):
    """403: inside the admin layout for an active staff member on an admin path; Django's page otherwise."""
    if is_admin_viewer(request):
        response = render_admin_error(
            request,
            status=403,
            heading="Permission denied",
            message="Your account does not have permission to do this.",
            exc=exception,
        )
        if response is not None:
            return response
    return defaults.permission_denied(request, exception)
