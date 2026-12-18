"""Which name each grand award shows: the label an admin typed for its class (this event only), else the name the sheet's
``Award:`` row gives, else the class's sponsor-neutral default. The SPA applies the same order
(``routes/events/SchedulePage/winners/winnersModel.ts``); this side explains it in the admin."""

from __future__ import annotations

from .defaults import neutral_award_label

# The schedule page's class order (scheduleModel.ts SECTION_ORDER); other classes follow in the order they appear.
CLASS_ORDER = ("CAP", "CEE", "ENGSL", "CSE")


def ordered_class_codes(codes) -> list[str]:
    """``codes`` once each, the schedule page's classes first in its order, then the others as they come."""
    unique = list(dict.fromkeys(code for code in codes if code))
    known = [code for code in CLASS_ORDER if code in unique]
    return known + [code for code in unique if code not in CLASS_ORDER]


def sheet_award_labels(grand_winners) -> dict[str, str]:
    """The first non-blank award name the sheet gives each class."""
    labels: dict[str, str] = {}
    for winner in grand_winners or []:
        if not isinstance(winner, dict):
            continue
        code, award = str(winner.get("section") or ""), str(winner.get("award") or "").strip()
        if code and award and code not in labels:
            labels[code] = award
    return labels


def label_class_codes(section_codes, grand_winners, display) -> list[str]:
    """The classes that get an award-label field: the schedule's classes, any class with a grand winner, and any class
    with a typed label (so a label left over from an earlier sync can still be cleared)."""
    winner_codes = [str(winner.get("section") or "") for winner in grand_winners or [] if isinstance(winner, dict)]
    return ordered_class_codes([*section_codes, *winner_codes, *display["award_labels"].keys()])


def award_label_sources(codes, grand_winners, display) -> list[dict]:
    """For each class: the label it shows, where that comes from, and the sheet's and the default label behind it."""
    sheet = sheet_award_labels(grand_winners)
    typed = display["award_labels"]
    sources = []
    for code in codes:
        default = neutral_award_label(code)
        if typed.get(code):
            label, source = typed[code], "custom"
        elif sheet.get(code):
            label, source = sheet[code], "sheet"
        else:
            label, source = default, "default"
        sources.append(
            {"code": code, "label": label, "source": source, "sheet": sheet.get(code, ""), "default": default}
        )
    return sources


def describe_label_source(item: dict) -> str:
    """One line for the admin, e.g. "From the sheet: TriCal Engineering Award"."""
    if item["source"] == "custom":
        sheet = f" (the sheet says {item['sheet']})" if item["sheet"] else ""
        return f"Typed here: {item['label']}{sheet}"
    if item["source"] == "sheet":
        return f"From the sheet: {item['label']}"
    return f"Default: {item['label']}"
