"""The winners section's display settings: version 1 and its defaults, which reproduce the section's original look.

``CurrentProjectSchedule.winners_display`` stores only the values that differ from these defaults. The keys are those of
the phases that have shipped: Phase 1 offers the heading, the event name, the grand awards (shown, style), an award
label per class and the track winners (shown); ``custom_html`` adds the admin's own HTML blocks (``custom_html.py``).
The SPA keeps a copy of the defaults (``features/events/api/winnersDisplay.ts``) for a backend that sends none; a test
on each side pins them to the same values.
"""

WINNERS_DISPLAY_VERSION = 1

DEFAULT_HEADING = "Winners!"
HEADING_MAX_LENGTH = 60
AWARD_LABEL_MAX_LENGTH = 80
CLASS_CODE_MAX_LENGTH = 32  # EventScheduleSection.code's max_length

GRAND_STYLES = ("line", "large", "card")
GRAND_STYLE_LABELS = {"line": "Line", "large": "Large", "card": "Card"}

WINNERS_DISPLAY_DEFAULTS = {
    "version": WINNERS_DISPLAY_VERSION,
    "heading": DEFAULT_HEADING,
    "show_event_name": True,
    "grand": {"show": True, "style": "line"},
    "award_labels": {},
    "tracks": {"show": True},
    "custom_html": [],
}

# The schedule page's sponsor-neutral award names, used when neither the admin nor the sheet names an award. They
# mirror GRAND_AWARD_LABELS in pages/src/routes/events/SchedulePage/winners/winnersModel.ts.
NEUTRAL_AWARD_LABELS = {
    "CAP": "Engineering Award",
    "CSE": "Software Award",
    "CEE": "Civil & Environmental Award",
    "ENGSL": "Engineering Award",
}
NEUTRAL_AWARD_FALLBACK = "Grand Award"


def neutral_award_label(class_code: str) -> str:
    return NEUTRAL_AWARD_LABELS.get(class_code, NEUTRAL_AWARD_FALLBACK)
