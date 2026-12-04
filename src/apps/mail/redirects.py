"""Allowed redirect destinations for emailed login links."""

import re

from apps.cms.app_routes import APP_ROUTES
from apps.cms.models import CMSPage

DEFAULT_LOGIN_REDIRECT_PATH = "/account"
# The redirect_path columns (LoginLinkToken, SmsLinkToken) and EmailCampaign.login_redirect_path are max_length=200:
# a longer path (an event page with a very long slug) would fail the INSERT on PostgreSQL.
MAX_REDIRECT_PATH_LENGTH = 200
_UNSAFE_PATH_RE = re.compile(r"^/[/\\]|\\|%(?:2f|5c|09|0a|0d)", re.IGNORECASE)


def is_safe_internal_redirect_path(path: str | None) -> bool:
    value = (path or "").strip()
    return (
        bool(value) and len(value) <= MAX_REDIRECT_PATH_LENGTH and value.startswith("/") and not value.startswith("//")
    )


def is_strict_internal_path(path: str | None) -> bool:
    """A page on this site by the SPA's own rule (``getSafeInternalRedirectPath``): one leading slash, no backslash,
    no space or control character, and no encoded slash, backslash, tab or line break. SMS links use it."""
    value = (path or "").strip()
    if not value.startswith("/") or len(value) > MAX_REDIRECT_PATH_LENGTH or _UNSAFE_PATH_RE.search(value):
        return False
    return not any(ord(char) <= 0x20 or ord(char) == 0x7F for char in value)


def get_login_link_redirect_path(campaign) -> str:
    candidate = getattr(campaign, "login_redirect_path", None) if campaign is not None else None
    return candidate.strip() if is_safe_internal_redirect_path(candidate) else DEFAULT_LOGIN_REDIRECT_PATH


def get_login_redirect_choices(*, current_path: str | None = None) -> list[tuple[str, str]]:
    choices = [(DEFAULT_LOGIN_REDIRECT_PATH, f"Account ({DEFAULT_LOGIN_REDIRECT_PATH})")]
    seen = {DEFAULT_LOGIN_REDIRECT_PATH}

    for route in APP_ROUTES:
        path = route.get("url", "").strip()
        if not is_safe_internal_redirect_path(path) or path in seen:
            continue
        title = route.get("title", path)
        choices.append((path, f"{title} ({path})"))
        seen.add(path)

    try:
        from apps.event.models import Event

        open_events = Event.objects.filter(registration_open=True).order_by("date", "name")
        for event in open_events:
            path = f"/event-registration?event={event.slug}"
            # EmailCampaign.login_redirect_path and LoginLinkToken.redirect_path are max_length=200.
            if path in seen or len(path) > 200:
                continue
            choices.append((path, f"Event Registration — {event.name} ({path})"))
            seen.add(path)
    except Exception:
        pass

    try:
        cms_pages = CMSPage.objects.filter(status="published").order_by("title").values("route", "title")
        for page in cms_pages:
            path = page["route"]
            if not is_safe_internal_redirect_path(path) or path in seen:
                continue
            choices.append((path, f"{page['title']} ({path})"))
            seen.add(path)
    except Exception:
        pass

    if current_path and is_safe_internal_redirect_path(current_path) and current_path not in seen:
        choices.append((current_path, f"Current selection ({current_path})"))

    return choices
