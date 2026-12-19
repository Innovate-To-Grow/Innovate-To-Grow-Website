"""Per-event display settings of the schedule page's winners section (``CurrentProjectSchedule.winners_display``)."""

from .custom_html import (
    CUSTOM_HTML_DEFAULT_POSITION,
    CUSTOM_HTML_MAX_BLOCKS,
    CUSTOM_HTML_MAX_LENGTH,
    CUSTOM_HTML_POSITION_LABELS,
    CUSTOM_HTML_POSITIONS,
)
from .defaults import (
    AWARD_LABEL_MAX_LENGTH,
    DEFAULT_TEXT_SIZE,
    GRAND_STYLE_LABELS,
    GRAND_STYLES,
    HEADING_MAX_LENGTH,
    TEXT_SIZE_LABELS,
    TEXT_SIZE_TARGETS,
    TEXT_SIZES,
    WINNERS_DISPLAY_DEFAULTS,
    neutral_award_label,
)
from .examples import CUSTOM_HTML_EXAMPLE, CUSTOM_HTML_EXAMPLES
from .labels import award_label_sources, describe_label_source
from .normalize import (
    compact_winners_display,
    default_winners_display,
    has_winners_to_show,
    normalize_winners_display,
    public_winners_display,
    published_winners_display,
)
from .placeholders import placeholder_catalogue, project_name
from .preview import class_label_codes, preview_notes, winners_preview_payload
from .summary import describe_changes, display_summary

__all__ = [
    "AWARD_LABEL_MAX_LENGTH",
    "CUSTOM_HTML_DEFAULT_POSITION",
    "CUSTOM_HTML_EXAMPLE",
    "CUSTOM_HTML_EXAMPLES",
    "CUSTOM_HTML_MAX_BLOCKS",
    "CUSTOM_HTML_MAX_LENGTH",
    "CUSTOM_HTML_POSITIONS",
    "CUSTOM_HTML_POSITION_LABELS",
    "DEFAULT_TEXT_SIZE",
    "GRAND_STYLES",
    "GRAND_STYLE_LABELS",
    "HEADING_MAX_LENGTH",
    "TEXT_SIZES",
    "TEXT_SIZE_LABELS",
    "TEXT_SIZE_TARGETS",
    "WINNERS_DISPLAY_DEFAULTS",
    "award_label_sources",
    "class_label_codes",
    "compact_winners_display",
    "default_winners_display",
    "describe_changes",
    "describe_label_source",
    "display_summary",
    "has_winners_to_show",
    "neutral_award_label",
    "normalize_winners_display",
    "placeholder_catalogue",
    "preview_notes",
    "project_name",
    "public_winners_display",
    "published_winners_display",
    "winners_preview_payload",
]
