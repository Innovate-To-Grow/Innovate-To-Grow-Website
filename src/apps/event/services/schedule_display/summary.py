"""Plain-language descriptions of a schedule's winners settings: the change form's one-line summary and the change list
written to the admin log when the Winners display page saves."""

from __future__ import annotations

from .defaults import GRAND_STYLE_LABELS
from .labels import ordered_class_codes, sheet_award_labels


def _on_off(value: bool) -> str:
    return "on" if value else "off"


def _shown(value: bool) -> str:
    return "shown" if value else "hidden"


def display_summary(show_winners: bool, display: dict, grand_winners) -> str:
    """E.g. "Shown · Card style · Labels from the sheet"."""
    parts = ["Shown" if show_winners else "Hidden"]
    grand, tracks = display["grand"], display["tracks"]
    parts.append(f"{GRAND_STYLE_LABELS[grand['style']]} style" if grand["show"] else "Grand awards hidden")
    if not tracks["show"]:
        parts.append("Track winners hidden")
    if not grand["show"]:
        pass  # the award labels are not shown, so where they come from does not matter
    elif display["award_labels"]:
        parts.append("Custom labels: " + ", ".join(ordered_class_codes(display["award_labels"])))
    elif sheet_award_labels(grand_winners):
        parts.append("Labels from the sheet")
    elif grand_winners:
        parts.append("Default labels")
    return " · ".join(parts)


def _setting_changes(before: dict, after: dict) -> list[str]:
    rows = [
        ("Heading", repr(before["heading"]), repr(after["heading"])),
        ("Event name after the heading", _on_off(before["show_event_name"]), _on_off(after["show_event_name"])),
        ("Grand awards", _shown(before["grand"]["show"]), _shown(after["grand"]["show"])),
        ("Grand-award style", before["grand"]["style"], after["grand"]["style"]),
        ("Track winners", _shown(before["tracks"]["show"]), _shown(after["tracks"]["show"])),
    ]
    return [f"{name}: {old} → {new}" for name, old, new in rows if old != new]


def _label_changes(before: dict, after: dict) -> list[str]:
    old, new = before["award_labels"], after["award_labels"]
    codes = list(dict.fromkeys([*old, *new]))
    return [
        f"{code} label: {old.get(code, '')!r} → {new.get(code, '')!r}"
        for code in codes
        if old.get(code, "") != new.get(code, "")
    ]


def describe_changes(before_shown: bool, before: dict, after_shown: bool, after: dict) -> list[str]:
    """One entry per changed setting, e.g. "Grand-award style: line → card"; empty when nothing changed."""
    changes = [f"Show winners: {_on_off(before_shown)} → {_on_off(after_shown)}"] if before_shown != after_shown else []
    return changes + _setting_changes(before, after) + _label_changes(before, after)
