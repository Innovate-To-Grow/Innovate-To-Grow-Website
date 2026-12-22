"""Plain-text and link checks for admin-authored form text and respondent text answers.

Every string in a form definition is plain text: the SPA renders it as text, exports write it as literal data.
Markup is rejected (not escaped) so authors learn early that formatting is not supported.
"""

import re
from urllib.parse import urlsplit

from apps.cms.services.sanitization.sanitize import validate_safe_url

from .errors import InvalidValue

MARKUP_MESSAGE = "HTML is not allowed here; use plain text."
SCRIPT_LINK_MESSAGE = "Script links (javascript:) are not allowed."
CONTROL_MESSAGE = "Remove control characters from this text."

# "<b", "</p", "<!--", "<?xml", "< script": anything a browser or sanitizer could treat as a tag.
_MARKUP = re.compile(r"<\s*[a-zA-Z!/?]")
_SCRIPT_SCHEME = re.compile(r"(?:java|vb)script\s*:", re.IGNORECASE)
# C0/C1 controls except tab, line feed and carriage return, DEL, and bidirectional override/isolate marks.
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def check_plain_text(text: str) -> None:
    """Refuse control characters, markup and script links in admin-authored text (default answers included)."""
    if _CONTROL.search(text):
        raise InvalidValue(CONTROL_MESSAGE)
    if _MARKUP.search(text):
        raise InvalidValue(MARKUP_MESSAGE)
    if _SCRIPT_SCHEME.search(text):
        raise InvalidValue(SCRIPT_LINK_MESSAGE)


def clean_text(value, *, max_length: int, multiline: bool = False, label: str = "This text") -> str:
    """Validate admin-authored plain text: returns the stripped text ("" for None)."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise InvalidValue(f"{label} must be text.")
    text = _normalize_newlines(value)
    check_plain_text(text)
    text = text.strip() if multiline else " ".join(text.split())
    if len(text) > max_length:
        raise InvalidValue(f"{label} must be at most {max_length} characters.")
    return text


def clean_answer_text(value, *, multiline: bool = False) -> str:
    """Validate a respondent's text answer: markup is kept as literal text, control characters are refused."""
    if not isinstance(value, str):
        raise InvalidValue("Enter text.")
    text = _normalize_newlines(value)
    if _CONTROL.search(text):
        raise InvalidValue(CONTROL_MESSAGE)
    if not multiline:
        text = text.replace("\n", " ").replace("\t", " ")
    return text.strip()


def clean_link(value, *, max_length: int, label: str = "Link") -> str:
    """A safe link: a site-relative path ("/x", never "//x" or "/\\x") or an absolute http(s) URL."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise InvalidValue(f"{label} must be text.")
    link = value.strip()
    if not link:
        return ""
    if len(link) > max_length:
        raise InvalidValue(f"{label} must be at most {max_length} characters.")
    if _CONTROL.search(link) or any(ch.isspace() for ch in link) or "<" in link or ">" in link:
        raise InvalidValue(f"{label} must not contain spaces, markup or control characters.")
    if link.startswith("/"):
        if link.startswith(("//", "/\\")):
            raise InvalidValue(f"{label} must be a path on this site (starting with a single /) or an https:// URL.")
        return link
    return _absolute_link(link, label=label, https_only=False)


def clean_redirect(value, *, max_length: int, label: str = "Redirect URL") -> str:
    """A redirect target: a site-relative path or an absolute https:// URL (no plain http)."""
    link = clean_link(value, max_length=max_length, label=label)
    if link and not link.startswith("/"):
        _absolute_link(link, label=label, https_only=True)
    return link


def _absolute_link(link: str, *, label: str, https_only: bool) -> str:
    if _SCRIPT_SCHEME.search(link):
        raise InvalidValue(SCRIPT_LINK_MESSAGE)
    allowed = ("https",) if https_only else ("http", "https")
    match = _SCHEME.match(link)
    scheme = match.group(0)[:-1].lower() if match else ""
    parts = urlsplit(link)
    if scheme not in allowed or not parts.netloc or "\\" in link or not validate_safe_url(link):
        expected = "an https:// URL" if https_only else "an http:// or https:// URL"
        raise InvalidValue(f"{label} must be a path on this site (starting with /) or {expected}.")
    if "@" in parts.netloc:  # "https://trusted.example@evil.example" really goes to evil.example
        raise InvalidValue(f"{label} must not contain a user name or password.")
    return link
