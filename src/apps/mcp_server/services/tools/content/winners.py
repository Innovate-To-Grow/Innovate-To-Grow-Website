"""D-2: a schedule's winners display over MCP, through the Winners display page's own form (``WinnersDisplayForm``)
and save steps, so MCP stores only what a Save on the page would. ``get_winners_display`` reads the settings as the
page shows them; ``update_winners_display`` changes the display (heading, styles, award labels, text sizes, custom
HTML blocks) at write access. Turning Show winners on or off, the reveal, is the counterpart of the page's typed
phrase: the call stops for an Admin's approval in I2G Admin, which needs a full-access connection."""

import copy

from django.conf import settings
from django.urls import reverse

from apps.event.admin.schedule.winners_display import PAGE_URL_NAME, SAVED_MESSAGE, save_winners_display
from apps.event.admin.schedule.winners_form import WinnersDisplayForm
from apps.event.admin.schedule.winners_reveal import reveal_phrase
from apps.event.models import CurrentProjectSchedule
from apps.event.services.schedule_display import (
    award_label_sources,
    describe_changes,
    display_summary,
    normalize_winners_display,
    placeholder_catalogue,
    preview_notes,
    winners_preview_payload,
)
from apps.mcp_server.services.oauth.urls import issuer

from ...audit.snapshots import reload_rows
from ..admin.records.chunks import CHUNK_JSON_BUDGET
from ..core import WRITE, Tool, ToolError, register
from ..core.admin_request import collected_messages
from ..core.results import to_json
from ..sheets.common import check_optional, require_admin, uuid_arg
from .winners_input import CHOICES, SCHEDULE_ID, UPDATE_SCHEMA, form_data, form_errors

REVEAL_REASONS = {
    True: "Turns Show winners on: visitors will see this event's winners.",
    False: "Turns Show winners off: visitors will no longer see this event's winners.",
}
LONG_HTML_NOTE = (
    "The custom HTML is too long for one result, so its blocks come without their HTML (html_length instead). Read "
    "it with get_record (model event.CurrentProjectSchedule, pk {pk}, field winners_display) and 'offset'."
)


def get_winners_display(ctx, arguments: dict) -> dict:
    check_optional(arguments, {"schedule_id"})
    schedule, _model_admin, _request = _schedule(ctx, arguments, "view")
    display = normalize_winners_display(schedule.winners_display)
    form = WinnersDisplayForm(schedule=schedule)
    payload = winners_preview_payload(schedule)
    labels = award_label_sources(form.label_codes, schedule.grand_winners, display)
    ctx.count_rows(1)
    result = {
        **_about(schedule),
        "summary": display_summary(schedule.show_winners, display, schedule.grand_winners),
        "display": display,
        "award_labels": [{**item, "class_name": form.class_names.get(item["code"], "")} for item in labels],
        "notes": preview_notes(schedule, payload),
        "placeholders": {
            entry["token"]: entry["value"] for group in placeholder_catalogue(payload) for entry in group["entries"]
        },
        "choices": CHOICES,
    }
    return _within_cap(result)


def winners_form(schedule, arguments):
    form = WinnersDisplayForm(form_data(WinnersDisplayForm(schedule=schedule), schedule, arguments), schedule=schedule)
    if not form.is_valid():
        raise ToolError("Nothing was saved. " + form_errors(form))
    return form


def update_winners_display(ctx, arguments: dict) -> dict:
    schedule, model_admin, request = _schedule(ctx, arguments, "change", lock=True)
    form = winners_form(schedule, arguments)
    ctx.bind_rows([schedule])
    before_shown, before_stored = schedule.show_winners, schedule.winners_display
    after_shown = form.cleaned_data["show_winners"]
    changes = describe_changes(before_shown, normalize_winners_display(before_stored), after_shown, form.display())
    draft = copy.copy(schedule)
    form.apply(draft)
    if not changes and draft.winners_display == before_stored:
        return {**_about(schedule), "changed": False, "message": "Nothing changed, so nothing was saved."}
    if after_shown != before_shown:
        ctx.require_approval(
            [REVEAL_REASONS[after_shown]],
            {**_about(schedule), "changes": changes, "confirmation_phrase": reveal_phrase(after_shown)},
        )
    elif before_shown:
        ctx.require_approval(["Changes the visible winners display."], {**_about(schedule), "changes": changes})
    label = CurrentProjectSchedule._meta.label
    pending = ctx.begin_change("update", label, [schedule], object_pk=schedule.pk, object_repr=schedule)
    save_winners_display(model_admin, request, schedule, form)
    ctx.finish_change(pending, reload_rows([schedule]))
    result = {
        **_about(schedule),
        "changed": True,
        "changes": changes or ["Stored settings normalized"],
        "summary": display_summary(schedule.show_winners, form.display(), schedule.grand_winners),
        "display": normalize_winners_display(schedule.winners_display),
        "notes": preview_notes(schedule, winners_preview_payload(schedule)),
        "message": SAVED_MESSAGE.strip(),
        "messages": collected_messages(request),
    }
    return _within_cap(result)


def _schedule(ctx, arguments: dict, permission: str, *, lock: bool = False):
    """The schedule ``schedule_id`` names (a read without it: the active one), once the owner may ``permission`` it.
    A write locks its row until the call ends, as the page's Save holds it while it saves."""
    model_admin, request = require_admin(ctx, CurrentProjectSchedule, permission)
    visible = model_admin.get_queryset(request)
    if not lock and not arguments.get("schedule_id"):
        schedule = CurrentProjectSchedule.load()
        if schedule is None or not visible.filter(pk=schedule.pk).exists():
            raise ToolError("No schedule is active. Give schedule_id (search_records event.CurrentProjectSchedule).")
    else:
        pk = uuid_arg(arguments, "schedule_id")
        if lock:
            CurrentProjectSchedule.objects.select_for_update().filter(pk=pk).exists()
        schedule = visible.filter(pk=pk).first()
        if schedule is None:
            raise ToolError("No schedule has that schedule_id.")
    model_admin, request = require_admin(ctx, CurrentProjectSchedule, permission, schedule)
    return schedule, model_admin, request


def _about(schedule) -> dict:
    frontend = (getattr(settings, "FRONTEND_URL", "") or "").rstrip("/")
    query = "" if schedule.is_active else f"?schedule_id={schedule.pk}"
    return {
        "schedule_id": str(schedule.pk),
        "schedule_name": schedule.name,
        "is_active": schedule.is_active,
        "show_winners": schedule.show_winners,
        "admin_url": issuer() + reverse(PAGE_URL_NAME, args=[schedule.pk]),
        "public_url": f"{frontend}/schedule{query}",
    }


def _within_cap(result: dict) -> dict:
    """Custom HTML too long for one result (it may hold 10 blocks of 20,000 characters): the blocks without it."""
    if len(to_json(result)) <= CHUNK_JSON_BUDGET:
        return result
    for block in result["display"]["custom_html"]:
        block["html_length"] = len(block.pop("html"))
    result["notes"].append({"level": "info", "text": LONG_HTML_NOTE.format(pk=result["schedule_id"])})
    return result


register(
    Tool(
        name="get_winners_display",
        title="Read a schedule's winners display",
        description=(
            "Read how a project schedule shows its winners, as I2G Admin's Winners display page does: Show winners "
            "(the reveal), the heading, the grand-award style, each class's award label and where it comes from, the "
            "text sizes and the custom HTML blocks, with notes on what visitors see, the {{placeholders}} custom HTML "
            "can use (with their values now) and the choices update_winners_display takes. Without schedule_id it "
            "reads the active schedule."
        ),
        handler=get_winners_display,
        input_schema={"properties": {"schedule_id": SCHEDULE_ID}},
        single_record=True,
    )
)

register(
    Tool(
        name="update_winners_display",
        title="Change a schedule's winners display",
        description=(
            "Change how a project schedule shows its winners, validated as on I2G Admin's Winners display page. Give "
            "only what changes; everything else keeps its saved value. custom_html replaces the list of blocks: keep "
            "a block's id to change it in place (what you leave out of it stays as saved) and leave a block out to "
            "remove it. Turning show_winners on or off (the reveal) stops for an Admin's approval in I2G Admin, "
            "which needs full access. Changes to a visible display also need approval. Visitors see a change within "
            "about 1-6 minutes (the site's CDN cache)."
        ),
        handler=update_winners_display,
        input_schema=UPDATE_SCHEMA,
        access=WRITE,
    )
)
