"""Per-event display settings of the schedule page's winners section (``CurrentProjectSchedule.winners_display``)."""

from .defaults import (
    AWARD_LABEL_MAX_LENGTH,
    GRAND_STYLE_LABELS,
    GRAND_STYLES,
    HEADING_MAX_LENGTH,
    WINNERS_DISPLAY_DEFAULTS,
    neutral_award_label,
)
from .labels import award_label_sources, describe_label_source
from .normalize import compact_winners_display, default_winners_display, normalize_winners_display
from .preview import class_label_codes, preview_notes, winners_preview_payload
from .summary import describe_changes, display_summary

__all__ = [
    "AWARD_LABEL_MAX_LENGTH",
    "GRAND_STYLES",
    "GRAND_STYLE_LABELS",
    "HEADING_MAX_LENGTH",
    "WINNERS_DISPLAY_DEFAULTS",
    "award_label_sources",
    "class_label_codes",
    "compact_winners_display",
    "default_winners_display",
    "describe_changes",
    "describe_label_source",
    "display_summary",
    "neutral_award_label",
    "normalize_winners_display",
    "preview_notes",
    "winners_preview_payload",
]
