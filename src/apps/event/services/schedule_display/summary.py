"""Plain-language descriptions of a schedule's winners settings: the change form's one-line summary and the change list
written to the admin log when the Winners display page saves."""

from __future__ import annotations

from .custom_html import CUSTOM_HTML_POSITION_LABELS
from .defaults import DEFAULT_TEXT_SIZE, GRAND_STYLE_LABELS, TEXT_SIZE_LABELS, TEXT_SIZE_TARGETS
from .labels import ordered_class_codes, sheet_award_labels


def _on_off(value: bool) -> str:
    return "on" if value else "off"


def _shown(value: bool) -> str:
    return "shown" if value else "hidden"


def _size(size: str) -> str:
    return TEXT_SIZE_LABELS[size].lower()


def _sizes_summary(sizes: dict) -> list[str]:
    """E.g. "Text sizes: heading large, track winners small"; nothing while every part has the default size."""
    changed = [
        f"{TEXT_SIZE_TARGETS[target][0].lower()} {_size(size)}"
        for target, size in sizes.items()
        if size != DEFAULT_TEXT_SIZE
    ]
    return ["Text sizes: " + ", ".join(changed)] if changed else []


def _custom_html_summary(blocks: list[dict]) -> list[str]:
    if not blocks:
        return []
    off = sum(not block["enabled"] for block in blocks)
    text = f"{len(blocks)} custom HTML block{'' if len(blocks) == 1 else 's'}"
    return [f"{text} ({off} off)" if off else text]


def display_summary(show_winners: bool, display: dict, grand_winners) -> str:
    """E.g. "Shown · Card style · Labels from the sheet · Text sizes: heading large · 2 custom HTML blocks"."""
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
    return " · ".join(parts + _sizes_summary(display["sizes"]) + _custom_html_summary(display["custom_html"]))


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


def _size_changes(before: dict, after: dict) -> list[str]:
    """E.g. "Heading text size: default → large"."""
    old, new = before["sizes"], after["sizes"]
    return [
        f"{name} text size: {_size(old[target])} → {_size(new[target])}"
        for target, (name, _hint) in TEXT_SIZE_TARGETS.items()
        if old[target] != new[target]
    ]


def _place(block: dict) -> str:
    return CUSTOM_HTML_POSITION_LABELS[block["position"]].lower()


def _block_changes(number: int, old: dict | None, new: dict) -> list[str]:
    name = f"Custom HTML block {number}"
    if old is None:
        return [f"{name} added ({_place(new)})"]
    changes = [f"{name} moved: {_place(old)} → {_place(new)}"] if old["position"] != new["position"] else []
    if old["enabled"] != new["enabled"]:
        changes.append(f"{name}: {_on_off(old['enabled'])} → {_on_off(new['enabled'])}")
    if old["html"] != new["html"]:
        changes.append(f"{name} HTML edited")
    return changes


def _custom_html_changes(before: dict, after: dict) -> list[str]:
    """Blocks are matched by id: added, moved, switched on or off, edited, removed, or put in another order."""
    old = {block["id"]: block for block in before["custom_html"]}
    new_ids = [block["id"] for block in after["custom_html"]]
    changes = []
    for number, block in enumerate(after["custom_html"], start=1):
        changes += _block_changes(number, old.get(block["id"]), block)
    changes += [f"Custom HTML block removed ({_place(block)})" for block in old.values() if block["id"] not in new_ids]
    if [block_id for block_id in old if block_id in new_ids] != [block_id for block_id in new_ids if block_id in old]:
        changes.append("Custom HTML blocks put in another order")
    return changes


def describe_changes(before_shown: bool, before: dict, after_shown: bool, after: dict) -> list[str]:
    """One entry per changed setting, e.g. "Grand-award style: line → card"; empty when nothing changed."""
    changes = [f"Show winners: {_on_off(before_shown)} → {_on_off(after_shown)}"] if before_shown != after_shown else []
    changes += _setting_changes(before, after) + _label_changes(before, after) + _size_changes(before, after)
    return changes + _custom_html_changes(before, after)
