"""A schedule with winners, for the winners display tests (the services, the admin page and the public API)."""

from apps.event.models import CurrentProjectSchedule, EventScheduleSection, EventScheduleTrack

GRAND_WINNERS = [
    {"section": "CAP", "winner": "CAP-202: Once Upon a Spine", "award": "TriCal Engineering Award"},
    {"section": "CSE", "winner": "CSE-417: CADalysts", "award": ""},
]


def make_winners_schedule(name="2026 Fall I2G Event", **fields):
    """A schedule with a CAP class (a winner on track 1 of two) and a CSE class (no track winner)."""
    fields.setdefault("grand_winners", GRAND_WINNERS)
    schedule = CurrentProjectSchedule.objects.create(name=name, **fields)
    cap = EventScheduleSection.objects.create(config=schedule, code="CAP", label="Engineering Capstone")
    cse = EventScheduleSection.objects.create(
        config=schedule, code="CSE", label="Software Engineering", display_order=1
    )
    EventScheduleTrack.objects.create(
        section=cap, track_number=1, topic="Mechanics", room="GLCR 165", winner="CAP-203: Power Aspire"
    )
    EventScheduleTrack.objects.create(section=cap, track_number=2, topic="Health", display_order=1)
    EventScheduleTrack.objects.create(section=cse, track_number=5, topic="Tools", room="COB 105")
    return schedule
