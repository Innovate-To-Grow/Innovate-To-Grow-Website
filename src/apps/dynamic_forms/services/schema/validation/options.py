"""Choice options ``[{"id", "label"}, ...]`` and allowed email domains."""

import re

from ..common.errors import InvalidValue
from ..common.plain_text import clean_text
from ..registry.base import OPTION_ID_PATTERN, OPTION_LABEL_MAX, RESERVED_IDS, ConfigKey

_OPTION_ID = re.compile(OPTION_ID_PATTERN, re.ASCII)  # always fullmatch: "$" alone accepts a trailing newline
_OPTION_KEYS = frozenset({"id", "label"})
_DOMAIN = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


def _clean_option(raw) -> dict:
    if not isinstance(raw, dict) or set(raw) - _OPTION_KEYS:
        raise InvalidValue('Each option must be an object with only an "id" and a "label".')
    option_id = raw.get("id")
    if not isinstance(option_id, str) or not _OPTION_ID.fullmatch(option_id):
        raise InvalidValue("Option ids must be 1-40 lowercase letters, digits or underscores.")
    if option_id in RESERVED_IDS:
        raise InvalidValue(f'The option id "{option_id}" is reserved; choose another id.')
    label = clean_text(raw.get("label"), max_length=OPTION_LABEL_MAX, label="Option label")
    if not label:
        raise InvalidValue("Every option needs a label.")
    return {"id": option_id, "label": label}


def clean_options(raw, spec: ConfigKey) -> list[dict]:
    """1..max_items options with unique ids and unique (case-insensitive) labels. Ids are kept as given."""
    if not isinstance(raw, list):
        raise InvalidValue("Options must be a list.")
    if not raw:
        raise InvalidValue("Add at least one option.")
    if spec.max_items is not None and len(raw) > spec.max_items:
        raise InvalidValue(f"Use at most {spec.max_items} options.")
    options = [_clean_option(option) for option in raw]
    seen_ids, seen_labels = set(), set()
    for option in options:
        if option["id"] in seen_ids:
            raise InvalidValue(f'The option id "{option["id"]}" is used more than once.')
        if option["label"].casefold() in seen_labels:
            raise InvalidValue(f'The option "{option["label"]}" is listed more than once.')
        seen_ids.add(option["id"])
        seen_labels.add(option["label"].casefold())
    return options


def clean_domains(raw, spec: ConfigKey) -> list[str]:
    """Lower-case domains without "@", de-duplicated in the given order."""
    if not isinstance(raw, list) or not all(isinstance(domain, str) for domain in raw):
        raise InvalidValue(f"{spec.label} must be a list of domains.")
    domains: list[str] = []
    for value in raw:
        domain = value.strip().lower().lstrip("@").rstrip(".")
        if not domain:
            continue
        if not _DOMAIN.fullmatch(domain):
            raise InvalidValue(f'"{domain[:80]}" is not a valid email domain (for example ucmerced.edu).')
        if domain not in domains:
            domains.append(domain)
    if spec.max_items is not None and len(domains) > spec.max_items:
        raise InvalidValue(f"Use at most {spec.max_items} email domains.")
    return domains
