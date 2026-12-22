from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup
from django.core.cache import cache
from imap_tools import AND

from .connection import GmailImportError, resolve_gmail_mailbox
from .credential_mail import WITHOUT_CREDENTIAL_MAIL, is_credential_mail, without_credential_mail

logger = logging.getLogger(__name__)

GMAIL_LIST_CACHE_TTL = 300
GMAIL_MSG_CACHE_TTL = 1800
LOGIN_LINK_PLACEHOLDER = "{{ login_link }}"
# Matches both the current /login-link path and the legacy /magic-login alias.
LOGIN_LINK_URL_RE = re.compile(r"(?P<url>[^\s\"'<>]*/(?:login-link|magic-login)/?[?#][^\s\"'<>]+)")
# A copy of a sent campaign carries its recipient's personal, long-lived /mail/unsubscribe/<token>/ (or resubscribe) link.
MEMBER_LINK_URL_RE = re.compile(r"[^\s\"'<>]*/mail/(?:unsubscribe|resubscribe)/[^\s\"'<>/?#]+/?[^\s\"'<>]*")
MEMBER_LINK_PLACEHOLDER = "#"


def list_recent_sent_messages(
    limit: int = 5,
    mailbox: str | None = None,
    *,
    force_refresh: bool = False,
) -> list[dict[str, Any]]:
    resolved_mailbox = resolve_gmail_mailbox(mailbox)
    cache_key = f"gmail_import:list:{resolved_mailbox}:{limit}"
    if not force_refresh:
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

    try:
        import apps.mail.services.campaign.gmail_import as gmail_api

        with gmail_api._open_mailbox(mailbox=resolved_mailbox) as client:
            # Credential mail (sign-in codes, login links, invitations, tickets) is never listed, shown or cached.
            fetched = client.fetch(WITHOUT_CREDENTIAL_MAIL, limit=limit, reverse=True, mark_seen=False, bulk=True)
            messages = without_credential_mail(fetched)
    except GmailImportError:
        raise
    except Exception as exc:  # pragma: no cover - exercised in tests with mocks
        logger.exception("Failed to list recent sent Gmail messages for %s.", resolved_mailbox)
        raise GmailImportError("Failed to load recent sent Gmail messages.") from exc

    summaries = [message_summary(message) for message in messages]
    cache.set(cache_key, summaries, GMAIL_LIST_CACHE_TTL)
    return summaries


def fetch_message_html_fragment(
    message_id: str,
    mailbox: str | None = None,
    *,
    use_cache: bool = True,
) -> str:
    resolved_mailbox = resolve_gmail_mailbox(mailbox)
    cache_key = f"gmail_import:msg:{resolved_mailbox}:{message_id}"
    if use_cache:
        cached = cache.get(cache_key)
        if cached is not None:
            return redact_login_link_urls(cached)

    try:
        import apps.mail.services.campaign.gmail_import as gmail_api

        with gmail_api._open_mailbox(mailbox=resolved_mailbox) as client:
            message = find_message_by_uid(client, message_id)
            html = normalize_html_fragment(getattr(message, "html", "") or "")
    except GmailImportError:
        raise
    except Exception as exc:  # pragma: no cover - exercised in tests with mocks
        logger.exception("Failed to fetch Gmail message %s for %s.", message_id, resolved_mailbox)
        raise GmailImportError("Failed to fetch the selected Gmail message.") from exc

    if not html:
        raise GmailImportError("The selected Gmail message does not contain an HTML body.")
    cache.set(cache_key, html, GMAIL_MSG_CACHE_TTL)
    return html


def message_summary(message: Any) -> dict[str, Any]:
    html = normalize_html_fragment(getattr(message, "html", "") or "")
    return {
        "message_id": str(getattr(message, "uid", "") or ""),
        "subject": str(getattr(message, "subject", "") or "").strip() or "(No subject)",
        "sent_at": format_sent_at(getattr(message, "date", None)),
        "snippet": build_snippet(message),
        "has_html": bool(html),
    }


def format_sent_at(value: Any) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %I:%M %p %Z").strip()
    if value:
        return str(value)
    return ""


def build_snippet(message: Any) -> str:
    html = str(getattr(message, "html", "") or "").strip()
    text = str(getattr(message, "text", "") or "").strip()
    source = html or text
    if not source:
        return ""
    snippet = " ".join(BeautifulSoup(source, "html.parser").get_text(" ").split())
    return snippet[:157].rstrip() + "..." if len(snippet) > 160 else snippet


def normalize_html_fragment(html: str) -> str:
    normalized = str(html or "").strip()
    if not normalized:
        return ""
    soup = BeautifulSoup(normalized, "html.parser")
    if soup.body is not None:
        body_html = "".join(str(child) for child in soup.body.contents).strip()
        if body_html:
            return redact_login_link_urls(body_html)
    return redact_login_link_urls(normalized)


def redact_login_link_urls(html: str) -> str:
    """Replace imported, token-bearing login-link URLs with the safe placeholder, and a recipient's personal
    unsubscribe / resubscribe URLs with ``#`` (the sent campaign gets its own at send time)."""
    normalized = str(html or "")
    if not normalized:
        return ""

    soup = BeautifulSoup(normalized, "html.parser")
    for tag in soup.find_all(True):
        for attr_name, attr_value in list(tag.attrs.items()):
            if isinstance(attr_value, str):
                tag[attr_name] = _replace_login_link_urls(attr_value)
            elif isinstance(attr_value, list):
                tag[attr_name] = [
                    _replace_login_link_urls(value) if isinstance(value, str) else value for value in attr_value
                ]

    for text_node in soup.find_all(string=True):
        scrubbed = _replace_login_link_urls(str(text_node))
        if scrubbed != text_node:
            text_node.replace_with(scrubbed)

    return str(soup).strip()


def _replace_login_link_urls(value: str) -> str:
    def replacement(match):
        url = match.group("url")
        return LOGIN_LINK_PLACEHOLDER if _is_token_bearing_login_link_url(url) else url

    return MEMBER_LINK_URL_RE.sub(MEMBER_LINK_PLACEHOLDER, LOGIN_LINK_URL_RE.sub(replacement, value))


def _is_token_bearing_login_link_url(url: str) -> bool:
    parsed = urlsplit(url)
    path = parsed.path.rstrip("/")
    return (path.endswith("/login-link") or path.endswith("/magic-login")) and bool(
        parse_qs(parsed.fragment).get("token") or parse_qs(parsed.query).get("token")
    )


def find_message_by_uid(mailbox, message_id: str):
    criteria = AND(WITHOUT_CREDENTIAL_MAIL, uid=str(message_id))
    for message in mailbox.fetch(criteria, limit=1, mark_seen=False, bulk=False):
        if not is_credential_mail(message):
            return message
    raise GmailImportError("The selected Gmail message could not be found.")
