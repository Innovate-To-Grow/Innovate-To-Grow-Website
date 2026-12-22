"""Reading and writing ``winners_display``: one normalizer for the API, the admin form and the live preview.

Whatever is stored (an admin save, a hand edit, an older or newer release), ``normalize_winners_display`` returns the
complete settings: unknown keys are dropped and a value of the wrong type or outside its choices falls back to that
key's default, so a bad write can never break the public schedule API. ``compact_winners_display`` is what is stored:
only the values that differ from the defaults, or ``{}`` when none does. ``published_winners_display`` is what the site
gets: the same settings with the custom HTML sanitized, or none of it; ``public_winners_display`` sends the custom HTML
to visitors only while they see the winners section.
"""

from __future__ import annotations

import copy
import re
from typing import Any

from apps.core.utils.text import collapse_whitespace

from .custom_html import normalize_custom_html, publish_custom_html
from .defaults import (
    AWARD_LABEL_MAX_LENGTH,
    CLASS_CODE_MAX_LENGTH,
    DEFAULT_HEADING,
    DEFAULT_TEXT_SIZE,
    GRAND_STYLES,
    HEADING_MAX_LENGTH,
    TEXT_SIZE_TARGETS,
    TEXT_SIZES,
    WINNERS_DISPLAY_DEFAULTS,
    WINNERS_DISPLAY_VERSION,
)

_CLASS_CODE = re.compile(rf"[A-Za-z0-9]{{1,{CLASS_CODE_MAX_LENGTH}}}")


def clean_text(value: Any, max_length: int) -> str:
    """One line of plain text: whitespace runs collapsed, trimmed, then cut to ``max_length`` characters."""
    if not isinstance(value, str):
        return ""
    return collapse_whitespace(value)[:max_length].rstrip()


def _mapping(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _flag(value: Any, default: bool) -> bool:
    return value if isinstance(value, bool) else default


def _choice(value: Any, choices: tuple[str, ...], default: str) -> str:
    return value if isinstance(value, str) and value in choices else default


def normalize_award_labels(value: Any) -> dict[str, str]:
    """The typed award labels by class code (upper case); blank labels and keys that are not a class code dropped."""
    labels = {}
    for code, label in _mapping(value).items():
        text = clean_text(label, AWARD_LABEL_MAX_LENGTH)
        if isinstance(code, str) and _CLASS_CODE.fullmatch(code) and text:
            labels[code.upper()] = text
    return labels


def normalize_text_sizes(value: Any) -> dict[str, str]:
    """A size for each part that has one: the stored size if it is one of ``TEXT_SIZES``, else ``default``."""
    sizes = _mapping(value)
    return {target: _choice(sizes.get(target), TEXT_SIZES, DEFAULT_TEXT_SIZE) for target in TEXT_SIZE_TARGETS}


def normalize_winners_display(raw: Any) -> dict:
    """The complete, valid settings for a stored value (``{}``, ``None`` and junk give the defaults)."""
    data = _mapping(raw)
    grand, tracks = _mapping(data.get("grand")), _mapping(data.get("tracks"))
    defaults = WINNERS_DISPLAY_DEFAULTS
    return {
        "version": WINNERS_DISPLAY_VERSION,
        "heading": clean_text(data.get("heading"), HEADING_MAX_LENGTH) or DEFAULT_HEADING,
        "show_event_name": _flag(data.get("show_event_name"), defaults["show_event_name"]),
        "grand": {
            "show": _flag(grand.get("show"), defaults["grand"]["show"]),
            "style": _choice(grand.get("style"), GRAND_STYLES, defaults["grand"]["style"]),
        },
        "award_labels": normalize_award_labels(data.get("award_labels")),
        "tracks": {"show": _flag(tracks.get("show"), defaults["tracks"]["show"])},
        "custom_html": normalize_custom_html(data.get("custom_html")),
        "sizes": normalize_text_sizes(data.get("sizes")),
    }


def published_winners_display(raw: Any, *, with_custom_html: bool) -> dict:
    """The settings as the site gets them: the custom HTML blocks that are switched on and not blank, sanitized; none at
    all without ``with_custom_html`` (hidden content never leaves)."""
    display = normalize_winners_display(raw)
    display["custom_html"] = publish_custom_html(display["custom_html"]) if with_custom_html else []
    return display


def has_winners_to_show(display: dict, grand_winners: list, sections: list[dict]) -> bool:
    """Whether a part the settings switch on has winners: the grand awards, or a track winner (``sections`` as in the
    schedule payload). The SPA's hasWinnersToShow; the section shows only then, and custom HTML never counts."""
    has_tracks = any(track["winner"] for section in sections for track in section["tracks"])
    return (display["grand"]["show"] and bool(grand_winners)) or (display["tracks"]["show"] and has_tracks)


def public_winners_display(raw: Any, *, show_winners: bool, grand_winners: list, sections: list[dict]) -> dict:
    """What the public schedule API sends. The custom HTML belongs to the winners section, so it leaves only while
    visitors see the section (Show winners on, and winners to show): a draft "Congratulations to …" stays private."""
    shown = show_winners and has_winners_to_show(normalize_winners_display(raw), grand_winners, sections)
    return published_winners_display(raw, with_custom_html=shown)


def default_winners_display() -> dict:
    return copy.deepcopy(WINNERS_DISPLAY_DEFAULTS)


def compact_winners_display(display: Any) -> dict:
    """What to store: the version and the values that differ from the defaults, or ``{}`` when nothing does."""
    normalized = normalize_winners_display(display)
    changed = {}
    for key, default in WINNERS_DISPLAY_DEFAULTS.items():
        value = normalized[key]
        if key in {"version", "award_labels"}:
            continue
        if isinstance(default, dict):
            differing = {name: item for name, item in value.items() if item != default[name]}
            if differing:
                changed[key] = differing
        elif value != default:
            changed[key] = value
    if normalized["award_labels"]:
        changed["award_labels"] = normalized["award_labels"]
    return {"version": WINNERS_DISPLAY_VERSION, **changed} if changed else {}
