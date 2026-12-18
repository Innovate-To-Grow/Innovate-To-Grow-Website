"""Publish (Schedule when the opening time is in the future), Close, Reopen, Archive and Unarchive.

Each is an object tool that opens a confirmation page describing the effect; only that page's POST acts. All need
the ``publish`` capability and go through the lifecycle services, which lock the form row and write the audit event.
Publishing sends the draft revision the confirmation page showed, so a draft saved meanwhile is never published
unseen. Scheduling goes through ``schedule`` (it states when the form opens, so a manually closed form is reopened to
open then); publishing now keeps a closed form closed.
"""

from django.contrib import messages
from django.http import HttpResponseNotAllowed, HttpResponseRedirect

from ...constants import LAYOUT_TYPES, LifecycleState
from ...services.lifecycle import (
    LifecycleError,
    StaleDraftError,
    archive,
    close,
    publish,
    reopen,
    schedule,
    unarchive,
)
from ...services.lifecycle.drafts import draft_items
from ..common import EMPTY, confirm_page, form_change_url, local_time, require
from .tools import is_scheduling

STALE_PUBLISH = "The draft changed after this page was opened. Review the latest draft, then publish again."

BLOCKED = {
    "publish": lambda form: (
        form.lifecycle_state == LifecycleState.ARCHIVED and "This form is archived. Unarchive it before publishing."
    ),
    "close": lambda form: (
        not (form.lifecycle_state == LifecycleState.PUBLISHED and form.published_version_id)
        and "Only a published form that is not closed can be closed."
    ),
    "reopen": lambda form: form.lifecycle_state != LifecycleState.CLOSED and "Only a closed form can be reopened.",
    "archive": lambda form: form.lifecycle_state == LifecycleState.ARCHIVED and "This form is already archived.",
    "unarchive": lambda form: (
        form.lifecycle_state != LifecycleState.ARCHIVED and "Only an archived form can be unarchived."
    ),
}


def error_lines(form, exc: LifecycleError) -> list[str]:
    """A lifecycle error as readable lines: question errors under the question's label, field errors by name."""
    labels = {item.get("id"): item.get("label") for item in draft_items(form) if isinstance(item, dict)}
    lines = []
    for key, texts in exc.errors.items():
        name = labels.get(key) or str(key).replace("_", " ").capitalize()
        lines += [text if key == "__all__" else f"{name}: {text}" for text in texts]
    return lines or [exc.message]


def _publish_page(form) -> dict:
    scheduling = is_scheduling(form)
    questions = sum(1 for item in draft_items(form) if isinstance(item, dict) and item.get("type") not in LAYOUT_TYPES)
    version = form.published_version
    paragraphs = [
        f"Respondents can answer from {local_time(form.opens_at)}; until then the form shows when it opens."
        if scheduling
        else "Respondents get the current draft as soon as you publish.",
        "Earlier responses keep the version they answered. Publishing without changes keeps the current version.",
    ]
    if form.lifecycle_state == LifecycleState.CLOSED:
        paragraphs.append(
            "The form is closed now. Scheduling reopens it: it accepts responses from the opening time."
            if scheduling
            else "The form stays closed after publishing: reopen it to accept responses again."
        )
    facts = [
        ("Questions in the draft", str(questions)),
        ("Opens", local_time(form.opens_at) if form.opens_at else "Immediately"),
        ("Closes", local_time(form.closes_at) if form.closes_at else "No closing time"),
        ("Response limit", str(form.max_responses) if form.max_responses else "No limit"),
        ("Published now", f"Version {version.number}" if version else "Never published"),
    ]
    title = "Schedule this form" if scheduling else "Publish this form"
    return {"title": title, "button": "Schedule" if scheduling else "Publish", "paragraphs": paragraphs, "facts": facts}


PAGES = {
    "publish": _publish_page,
    "close": lambda form: {
        "title": "Close this form",
        "button": "Close form",
        "paragraphs": [
            "The form stops accepting responses now and shows its closed message. Responses are kept.",
            f"Closed message: {form.closed_message or 'the default message'}",
        ],
    },
    "reopen": lambda form: {
        "title": "Reopen this form",
        "button": "Reopen",
        "paragraphs": ["The form accepts responses again (within its schedule and response limit)."],
    },
    "archive": lambda form: {
        "title": "Archive this form",
        "button": "Archive",
        "danger": True,
        "paragraphs": [
            "Respondents see the form as unavailable on every page that places it. Responses and files are kept.",
            "You can unarchive it later; it then stays closed until it is reopened.",
        ],
    },
    "unarchive": lambda form: {
        "title": "Unarchive this form",
        "button": "Unarchive",
        "paragraphs": [
            "A form that was published comes back closed (reopen it to accept responses); otherwise as a draft."
        ],
    },
}


def _revision(value):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return -1


def _perform(name, request, form) -> str:
    user = request.user
    if name == "publish":
        expected = _revision(request.POST.get("draft_revision"))
        if is_scheduling(form):
            version = schedule(form, user, opens_at=form.opens_at, expected_revision=expected)
            return f"“{form}” was scheduled (version {version.number})."
        version = publish(form, user, expected_revision=expected)
        return f"“{form}” was published (version {version.number})."
    {"close": close, "reopen": reopen, "archive": archive, "unarchive": unarchive}[name](form, user)
    done = {"close": "closed", "reopen": "reopened", "archive": "archived", "unarchive": "unarchived"}[name]
    return f"“{form}” was {done}."


def lifecycle_view(model_admin, request, form, name: str):
    require(request, form, "publish")
    if request.method not in ("GET", "HEAD", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    page = PAGES[name](form)
    blocked = BLOCKED[name](form)
    errors = [blocked] if blocked else []
    if request.method == "POST" and not blocked:
        try:
            success = _perform(name, request, form)
        except StaleDraftError:
            errors = [STALE_PUBLISH]
        except LifecycleError as exc:
            errors = error_lines(form, exc)
        else:
            messages.success(request, success)
            return HttpResponseRedirect(form_change_url(form.pk))
        form.refresh_from_db()
        page = PAGES[name](form)
    hidden = [("draft_revision", form.draft_revision)] if name == "publish" else []
    page.setdefault("facts", [])
    page["button"] = "" if blocked else page["button"]
    return confirm_page(
        request,
        model_admin,
        form,
        errors=errors,
        hidden=hidden,
        status=400 if errors and request.method == "POST" else 200,
        empty=EMPTY,
        **page,
    )
