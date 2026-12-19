"""The synced info an admin can put into custom HTML, such as ``{{winner 1}}``: what the Winners display page offers
(its Insert synced info buttons and the table under the HTML boxes), with the value each shows now.

The SPA fills the values in when it renders the section (``winnersPlaceholders.ts`` in
``pages/src/routes/events/SchedulePage/winners/``), so the site and the live preview always agree; this side mirrors its
numbering and values for the admin. Winner N counts the grand awards in the order the section shows them. Track
winner N counts the winning tracks the way the section shows them, class by class in the schedule page's order
(``CLASS_ORDER``, then the other classes by display order); ``{{track N}}`` and ``{{track N topic}}`` belong to the
same card as ``{{track winner N}}``. Every value is there whether or not its part of the section is shown.
"""

from __future__ import annotations

import re

from .defaults import neutral_award_label
from .labels import CLASS_ORDER

# "CAP-202: Once Upon a Spine": one word first, a colon, then the project. No nested repeats, so a long winner can't
# make the match slow. Mirrors TEAM_PREFIX in winnersPlaceholders.ts.
_TEAM_PREFIX = re.compile(r"\s*([^\s:]+)\s*:(.*)", re.DOTALL)
_DIGIT = re.compile(r"[0-9]")

_ABOUT = {
    "event_name": "The event's name",
    "heading": "The section's heading, as set above",
    "winner": "The winning team and project, as shown",
    "winner_name": "Only the project's name, after the team number and colon (all of it when there is none)",
    "award": "The award's name, as shown: typed on this page, else from the sheet, else the default",
    "track_winner": "The winning team and project on this track's card",
    "track": "The card's track, as the card shows it, for example “Track 3”",
    "track_topic": "The card's topic",
}


def project_name(winner: str) -> str:
    """The project's part of a winner: "Once Upon a Spine" for "CAP-202: Once Upon a Spine". All of the winner when it
    does not start with a team number (a first word with a digit, then a colon) or nothing follows the colon."""
    match = _TEAM_PREFIX.match(winner)
    name = match.group(2).strip() if match else ""
    return name if match and _DIGIT.search(match.group(1)) and name else winner


def _listed(winner: dict) -> bool:
    """Whether the section lists a grand award: it names a class and a winner (as ``parseWinnersPreviewMessage`` in
    previewMessage.ts reads it; the sheet sync stores no other kind)."""
    return all(isinstance(winner.get(key), str) and winner[key] for key in ("section", "winner"))


def _award_label(winner: dict, display: dict) -> str:
    """The grand award's name as the section shows it (``awardLabel`` in winnersModel.ts)."""
    code = str(winner.get("section") or "")
    typed = str(display["award_labels"].get(code.upper()) or "").strip()
    return typed or str(winner.get("award") or "").strip() or neutral_award_label(code)


def _section_rank(section: dict) -> tuple[int, int]:
    """The schedule page's class order (``orderSections`` in scheduleModel.ts)."""
    order = section.get("display_order") or 0
    code = section.get("code")
    return (CLASS_ORDER.index(code) if code in CLASS_ORDER else order + 100), order


def _winning_tracks(sections: list[dict]) -> list[tuple[str, dict]]:
    """Each track with a winner, with its class's code, in the order the section shows them."""
    ordered = sorted(sections, key=_section_rank)
    return [(section["code"], track) for section in ordered for track in section["tracks"] if track.get("winner")]


def _token(*words) -> str:
    return "{{" + " ".join(str(word) for word in words) + "}}"


def _entry(token: str, label: str, about: str, value) -> dict:
    return {"token": token, "label": label, "about": _ABOUT[about], "value": str(value or "")}


def _group(kind: str, name: str, code: str, entries: list[dict]) -> dict:
    return {"kind": kind, "title": f"{name} ({code})" if code else name, "entries": entries}


def placeholder_catalogue(payload: dict) -> list[dict]:
    """The synced info of a winners preview payload (``winners_preview_payload``), in groups: the event, then each grand
    award, then each track winner (``kind`` "event", "grand" or "track"). An entry has its usual spelling (``token``),
    the label of its button, what it shows (``about``) and its value now."""
    display = payload["winners_display"]
    event = [
        _entry(_token("event_name"), "Event name", "event_name", payload["event"]["name"]),
        _entry(_token("heading"), "Heading", "heading", display["heading"]),
    ]
    groups = [_group("event", "This event", "", event)]
    for number, winner in enumerate(filter(_listed, payload["grand_winners"]), start=1):
        text = winner["winner"]
        entries = [
            _entry(_token("winner", number), f"Winner {number}", "winner", text),
            _entry(_token("winner", number, "name"), f"Winner {number}'s project", "winner_name", project_name(text)),
            _entry(_token("award", number), f"Award {number}", "award", _award_label(winner, display)),
        ]
        groups.append(_group("grand", f"Grand award {number}", winner["section"], entries))
    for number, (code, track) in enumerate(_winning_tracks(payload["sections"]), start=1):
        track_name = f"Track {track['track_number']}"
        entries = [
            _entry(_token("track winner", number), f"Track winner {number}", "track_winner", track["winner"]),
            _entry(_token("track", number), f"Track winner {number}'s track", "track", track_name),
            _entry(_token("track", number, "topic"), f"Track winner {number}'s topic", "track_topic", track["topic"]),
        ]
        groups.append(_group("track", f"Track winner {number}", code, entries))
    return groups
