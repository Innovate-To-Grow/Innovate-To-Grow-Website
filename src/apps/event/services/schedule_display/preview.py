"""What the Winners display page's live preview shows: the winners part of a (draft) schedule, read straight from the
database, and notes for the admin. Winners and custom HTML are included even while Show winners is off, because only
staff see it. Nothing here writes, caches or contacts Google."""

from __future__ import annotations

from django.utils import timezone
from django.utils.formats import date_format

from .custom_html import custom_html_notes
from .labels import award_label_sources, label_class_codes
from .normalize import has_winners_to_show, normalize_winners_display, published_winners_display


def _track(track) -> dict:
    return {
        "id": str(track.pk),
        "track_number": track.track_number,
        "topic": track.topic,
        "room": track.room,
        "winner": track.winner,
        "display_order": track.display_order,
    }


def _sections(schedule) -> list[dict]:
    return [
        {
            "id": str(section.pk),
            "code": section.code,
            "label": section.label,
            "display_order": section.display_order,
            "tracks": [_track(track) for track in section.tracks.all()],
        }
        for section in schedule.schedule_sections.prefetch_related("tracks")
    ]


def _grand_winners(schedule) -> list[dict]:
    return [winner for winner in schedule.grand_winners or [] if isinstance(winner, dict)]


def winners_preview_payload(schedule) -> dict:
    """The schedule's winners and its display settings as the site gets them, in the shape of the public payload."""
    return {
        "event": {"id": str(schedule.pk), "name": schedule.name},
        "show_winners": schedule.show_winners,
        "grand_winners": _grand_winners(schedule),
        "sections": _sections(schedule),
        "winners_display": published_winners_display(schedule.winners_display, with_custom_html=True),
    }


def _visibility_notes(payload: dict) -> list[dict]:
    display = payload["winners_display"]
    has_grand = bool(payload["grand_winners"])
    has_tracks = any(track["winner"] for section in payload["sections"] for track in section["tracks"])
    shows_winners = has_winners_to_show(display, payload["grand_winners"], payload["sections"])
    notes = []
    if not payload["show_winners"]:
        notes.append({"level": "warning", "text": "Show winners is off: visitors see no winners section."})
    if not has_grand and not has_tracks:
        notes.append({"level": "warning", "text": "No winners synced yet: add them to the sheet, then pull it."})
    elif not shows_winners:
        notes.append({"level": "warning", "text": "With these settings the section has no winners to show."})
    if display["custom_html"] and not shows_winners:
        text = "Custom HTML shows only inside the winners section, so it is not shown either."
        notes.append({"level": "info", "text": text})
    return notes


def _sync_note(schedule) -> dict:
    if not schedule.last_synced_at:
        return {"level": "info", "text": "This schedule has not been synced from its sheet yet."}
    synced = date_format(timezone.localtime(schedule.last_synced_at), "j M Y, H:i")
    return {"level": "info", "text": f"Winners last synced {synced}."}


_SOURCE_TEXT = {"custom": "typed here", "sheet": "from the sheet", "default": "the default"}


def preview_notes(schedule, payload: dict) -> list[dict]:
    """The label of each class with a grand winner and where it comes from, what the site leaves out of the custom HTML,
    then whether visitors see the section."""
    winner_codes = label_class_codes([], payload["grand_winners"], {"award_labels": {}})
    notes = [
        {"level": "info", "text": f"{item['code']} label: {_SOURCE_TEXT[item['source']]} ({item['label']})."}
        for item in award_label_sources(winner_codes, payload["grand_winners"], payload["winners_display"])
    ]
    blocks = normalize_winners_display(schedule.winners_display)["custom_html"]
    notes += custom_html_notes(blocks, payload["winners_display"]["custom_html"])
    return notes + _visibility_notes(payload) + [_sync_note(schedule)]


def class_label_codes(schedule, display: dict) -> list[str]:
    """The classes whose award label the Winners display form offers."""
    section_codes = list(schedule.schedule_sections.values_list("code", flat=True))
    return label_class_codes(section_codes, _grand_winners(schedule), display)
