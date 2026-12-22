"""The Winners display page's typed confirmation. A Save that turns Show winners (the reveal) on or off waits for the
phrase "show winners" or "hide winners", typed in the box under the checkbox, as the admin's other typed confirmations
wait for their word (Switch primary email's ``switch``), and only while ``ADMIN_REQUIRE_CONFIRMATION`` is on (it is in
production). Every other Save stays one click; the live preview saves nothing and never asks. The change is measured
against the saved value, so a page left open while someone else changed Show winners cannot switch it back unasked."""

from django.conf import settings

FIELD = "reveal_confirm"


def confirmation_required() -> bool:
    return bool(getattr(settings, "ADMIN_REQUIRE_CONFIRMATION", True))


def reveal_phrase(show_winners: bool) -> str:
    """The phrase that confirms turning Show winners to ``show_winners``."""
    return "show winners" if show_winners else "hide winners"


def reveal_confirmed(request, schedule, form) -> bool:
    """Whether the valid ``form`` may be saved: it leaves Show winners as saved, confirmation is off, or the phrase for
    the change was typed (capitals and surrounding spaces do not matter, as in the other typed confirmations)."""
    target = form.cleaned_data["show_winners"]
    if target == schedule.show_winners or not confirmation_required():
        return True
    return str(request.POST.get(FIELD) or "").strip().lower() == reveal_phrase(target)


def refusal_message(schedule) -> str:
    target = not schedule.show_winners
    turning = "on" if target else "off"
    return f"Type “{reveal_phrase(target)}” to confirm turning Show winners {turning}. Nothing was saved."


def reveal_confirm_context(schedule, form, *, refused: bool) -> dict | None:
    """The confirmation box, or None while confirmation is off. It starts shown when the form already changes Show
    winners (a refused Save); the page's script shows and hides it as the checkbox changes."""
    if not confirmation_required():
        return None
    target = not schedule.show_winners
    return {
        "saved": schedule.show_winners,
        "phrase": reveal_phrase(target),
        "note": (
            "Saving turns Show winners on: visitors will see this event's winners."
            if target
            else "Saving turns Show winners off: visitors will no longer see this event's winners."
        ),
        "pending": form.is_bound and bool(form["show_winners"].value()) == target,
        "refused": refused,
    }
