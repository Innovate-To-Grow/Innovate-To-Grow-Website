"""Email, phone and URL answers (format only; verification is checked by the submission layer)."""

import re

from django.core.exceptions import ValidationError
from django.core.validators import EmailValidator, URLValidator

from ..common.errors import InvalidValue
from ..common.plain_text import clean_answer_text
from ..common.values import normalize_us_phone

EMAIL_MAX = 254
URL_MAX = 2000
# "mailto:", "javascript:"... but not "example.com:8080" (a colon followed by a port).
_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:(?!\d)")
_email_validator = EmailValidator(allowlist=())  # no bare "localhost" domains
_url_validator = URLValidator(schemes=["http", "https"])


def email_domain_allowed(address: str, allowed_domains) -> bool:
    """True when no domains are configured, or the address's domain is one of them or a subdomain of one."""
    if not allowed_domains:
        return True
    domain = address.rsplit("@", 1)[-1].lower()
    return any(domain == allowed or domain.endswith("." + allowed) for allowed in allowed_domains)


def normalize_email(raw, config: dict) -> str:
    if not isinstance(raw, str):
        raise InvalidValue("Enter an email address.")
    address = clean_answer_text(raw).lower()
    if len(address) > EMAIL_MAX:
        raise InvalidValue("Enter a valid email address.")
    try:
        _email_validator(address)
    except ValidationError:
        raise InvalidValue("Enter a valid email address.") from None
    allowed = config.get("allowed_domains") or []
    if not email_domain_allowed(address, allowed):
        domains = ", ".join(f"@{domain}" for domain in allowed)
        raise InvalidValue(f"Use an email address ending in {domains}.")
    return address


def normalize_phone(raw, config: dict) -> str:
    """Ten US national digits; E.164 (+1...) and common formatting are accepted."""
    return normalize_us_phone(raw)


def normalize_url(raw, config: dict) -> str:
    if not isinstance(raw, str):
        raise InvalidValue("Enter a web address.")
    url = clean_answer_text(raw)
    if any(ch.isspace() for ch in url):
        raise InvalidValue("Enter a valid web address starting with http:// or https://.")
    if not _SCHEME.match(url):
        url = f"https://{url}"  # "example.com/page" is accepted as an https address
    if len(url) > URL_MAX:
        raise InvalidValue(f"Use a web address of at most {URL_MAX} characters.")
    try:
        _url_validator(url)
    except ValidationError:
        raise InvalidValue("Enter a valid web address starting with http:// or https://.") from None
    return url
