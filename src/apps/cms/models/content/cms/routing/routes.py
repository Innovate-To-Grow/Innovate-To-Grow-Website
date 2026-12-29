import re

from django.conf import settings
from django.core.exceptions import ValidationError

ROUTE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*$")


def normalize_cms_route(route):
    """Normalize CMS route paths to a canonical leading-slash/no-trailing-slash form."""
    route = (route or "").strip()
    if not route:
        return "/"

    segments = [segment.strip() for segment in route.split("/") if segment.strip()]
    if not segments:
        return "/"

    return "/" + "/".join(segments)


def validate_cms_route(route):
    """Validate a normalized CMS route."""
    normalized = normalize_cms_route(route)

    if normalized == "/":
        return normalized

    for segment in normalized.strip("/").split("/"):
        if not ROUTE_SEGMENT_RE.fullmatch(segment):
            raise ValidationError(
                "Each path segment must use letters, numbers, hyphens, or underscores only.",
            )

    return normalized


def public_cms_url(page):
    """Build a frontend URL only if the published page is visible at its canonical route."""
    if page.status != "published":
        return None
    route = page.route
    if route == "/":
        from apps.cms.models import SiteSettings

        # The root record is a fallback when the selected homepage is unpublished or absent.
        selected = SiteSettings.objects.filter(pk=1, homepage_page__status="published")
        if selected.exclude(homepage_page_id=page.pk).exists():
            return None
    origin = settings.FRONTEND_URL.rstrip("/")
    if not origin:
        return None
    try:
        validated = validate_cms_route(route)
    except ValidationError:
        return None
    return origin + validated if validated == route else None
