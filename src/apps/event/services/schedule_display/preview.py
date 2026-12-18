"""What the Winners display page's live preview shows: the winners part of a (draft) schedule, read straight from the
database, and notes for the admin. Winners are included even while Show winners is off, because only staff see it.
Nothing here writes, caches or contacts Google."""

from __future__ import annotations

from django.utils import timezone
from django.utils.formats import date_format

from .labels import award_label_sources, label_class_codes
from .normalize import normalize_winners_display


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
    """The schedule's winners and its normalized display settings, in the shape of the public schedule payload."""
    return {
        "event": {"id": str(schedule.pk), "name": schedule.name},
        "show_winners": schedule.show_winners,
        "grand_winners": _grand_winners(schedule),
        "sections": _sections(schedule),
        "winners_display": normalize_winners_display(schedule.winners_display),
    }


def _visibility_notes(payload: dict) -> list[dict]:
    display = payload["winners_display"]
    has_grand = bool(payload["grand_winners"])
    has_tracks = any(track["winner"] for section in payload["sections"] for track in section["tracks"])
    notes = []
    if not payload["show_winners"]:
        notes.append({"level": "warning", "text": "Show winners is off: visitors see no winners section."})
    if not has_grand and not has_tracks:
        notes.append({"level": "warning", "text": "No winners synced yet: add them to the sheet, then pull it."})
    elif not (display["grand"]["show"] and has_grand) and not (display["tracks"]["show"] and has_tracks):
        notes.append({"level": "warning", "text": "With these settings the section has no winners to show."})
    return notes


def _sync_note(schedule) -> dict:
    if not schedule.last_synced_at:
        return {"level": "info", "text": "This schedule has not been synced from its sheet yet."}
    synced = date_format(timezone.localtime(schedule.last_synced_at), "j M Y, H:i")
    return {"level": "info", "text": f"Winners last synced {synced}."}


_SOURCE_TEXT = {"custom": "typed here", "sheet": "from the sheet", "default": "the default"}


def preview_notes(schedule, payload: dict) -> list[dict]:
    """The label of each class with a grand winner and where it comes from, then whether visitors see the section."""
    winner_codes = label_class_codes([], payload["grand_winners"], {"award_labels": {}})
    notes = [
        {"level": "info", "text": f"{item['code']} label: {_SOURCE_TEXT[item['source']]} ({item['label']})."}
        for item in award_label_sources(winner_codes, payload["grand_winners"], payload["winners_display"])
    ]
    return notes + _visibility_notes(payload) + [_sync_note(schedule)]


def class_label_codes(schedule, display: dict) -> list[str]:
    """The classes whose award label the Winners display form offers."""
    section_codes = list(schedule.schedule_sections.values_list("code", flat=True))
    return label_class_codes(section_codes, _grand_winners(schedule), display)
