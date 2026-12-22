"""A schedule's Winners display page: Show winners and how the winners section looks, beside a live preview that the
site itself renders (FRONTEND_URL/_winners-preview) from the unsaved form. The preview endpoint only reads: it validates
the form like Save, applies it to a copy of the schedule and answers with that copy's winners and settings. A Save that
turns Show winners on or off also needs its typed phrase (``winners_reveal``)."""

import copy

from django.conf import settings
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseNotAllowed, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html
from unfold.decorators import action

from ...models import CurrentProjectSchedule
from ...services.schedule_display import (
    CUSTOM_HTML_EXAMPLES,
    CUSTOM_HTML_MAX_BLOCKS,
    TEXT_SIZE_TARGETS,
    default_winners_display,
    describe_changes,
    display_summary,
    normalize_winners_display,
    placeholder_catalogue,
    preview_notes,
    winners_preview_payload,
)
from .winners_form import SIZE_FIELD_PREFIX, WinnersDisplayForm, custom_html_template_row
from .winners_reveal import refusal_message, reveal_confirm_context, reveal_confirmed

PAGE_TEMPLATE = "admin/event/currentprojectschedule/winners_display.html"
PAGE_URL_NAME = "admin:event_currentprojectschedule_winners_display"
SAVED_MESSAGE = "Saved. Visitors see the change within about 1–6 minutes (the site's CDN cache). "


class WinnersDisplayAdminMixin:
    """The Winners display page, its preview endpoint and the change form's summary (``CurrentProjectScheduleAdmin``)."""

    def get_urls(self):
        return [
            path(
                "<uuid:pk>/winners-display/",
                self.admin_site.admin_view(self.winners_display_view),
                name="event_currentprojectschedule_winners_display",
            ),
            path(
                "<uuid:pk>/winners-display/preview/",
                self.admin_site.admin_view(self.winners_display_preview_view),
                name="event_currentprojectschedule_winners_display_preview",
            ),
        ] + super().get_urls()

    @action(description="Winners display", url_path="open-winners-display", icon="emoji_events", permissions=["view"])
    def open_winners_display(self, request, object_id):
        """Row and change-form action: open the schedule's Winners display page."""
        schedule = CurrentProjectSchedule.load_by_id(object_id)
        if schedule is None:
            messages.error(request, "Schedule not found.")
            return redirect("admin:event_currentprojectschedule_changelist")
        return redirect(PAGE_URL_NAME, schedule.pk)

    @admin.display(description="Winners")
    def winners_display_summary(self, obj):
        if obj is None or obj._state.adding or not obj.pk:
            return "Save this schedule first; then set up how its winners are shown."
        summary = display_summary(obj.show_winners, normalize_winners_display(obj.winners_display), obj.grand_winners)
        return format_html(
            '<p class="i2g-winners-summary">{}</p><a class="i2g-admin-action" href="{}">'
            '<span class="material-symbols-outlined">emoji_events</span>Winners display</a>'
            '<p class="help">Show winners (the reveal), the heading, the grand-award style, the award labels, the text '
            "sizes and custom HTML blocks, with a live preview.</p>",
            summary,
            reverse(PAGE_URL_NAME, args=[obj.pk]),
        )

    def winners_display_view(self, request, pk):
        if request.method not in {"GET", "POST"}:
            return HttpResponseNotAllowed(["GET", "POST"])
        schedule = get_object_or_404(CurrentProjectSchedule, pk=pk)
        if not self.has_view_permission(request, schedule):
            raise PermissionDenied("You do not have permission to view this schedule.")
        can_change = self.has_change_permission(request, schedule)
        refused = False
        if request.method == "GET":
            form, status = WinnersDisplayForm(schedule=schedule), 200
        elif not can_change:
            raise PermissionDenied("You do not have permission to change this schedule.")
        else:
            form, status = WinnersDisplayForm(request.POST, schedule=schedule), 400
            if request.POST.get("action") == "save" and form.is_valid():
                if reveal_confirmed(request, schedule, form):
                    return self._save_winners_display(request, schedule, form)
                # Turning Show winners on or off without its typed phrase: the page again, as submitted, saving nothing.
                refused = True
                messages.error(request, refusal_message(schedule))
        context = self._winners_display_context(request, schedule, form, can_change, refused=refused)
        return TemplateResponse(request, PAGE_TEMPLATE, context, status=status)

    def winners_display_preview_view(self, request, pk):
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        schedule = get_object_or_404(CurrentProjectSchedule, pk=pk)
        if not self.has_change_permission(request, schedule):
            raise PermissionDenied("You do not have permission to preview this schedule's winners display.")
        form = WinnersDisplayForm(request.POST, schedule=schedule)
        if not form.is_valid():
            return JsonResponse({"errors": form.field_errors()}, status=400)
        draft = copy.copy(schedule)
        form.apply(draft)
        return JsonResponse(_preview_answer(draft))

    def _save_winners_display(self, request, schedule, form):
        if not save_winners_display(self, request, schedule, form):
            messages.info(request, "Nothing changed, so nothing was saved.")
            return redirect(PAGE_URL_NAME, schedule.pk)
        link = format_html(
            '<a href="{}" target="_blank" rel="noopener">View the schedule ↗</a>', _public_schedule_url(schedule)
        )
        messages.success(request, format_html("{}{}", SAVED_MESSAGE, link))
        return redirect(PAGE_URL_NAME, schedule.pk)

    def _winners_display_context(self, request, schedule, form, can_change, *, refused=False):
        saved_preview = _preview_answer(schedule)
        return {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "original": schedule,
            "title": "Winners display",
            "subtitle": schedule.name,
            "schedule": schedule,
            "form": form,
            "label_rows": form.label_rows(),
            "size_fields": [form[SIZE_FIELD_PREFIX + target] for target in TEXT_SIZE_TARGETS],
            "custom_html_rows": form.custom_html_rows(),
            "custom_html_template": custom_html_template_row(),
            "custom_html_max": CUSTOM_HTML_MAX_BLOCKS,
            "custom_html_examples": CUSTOM_HTML_EXAMPLES,
            "placeholder_groups": saved_preview["placeholders"],
            "can_change": can_change,
            "reveal_confirm": reveal_confirm_context(schedule, form, refused=refused) if can_change else None,
            "preview_url": reverse(f"{PAGE_URL_NAME}_preview", args=[schedule.pk]) if can_change else "",
            "frontend_url": _frontend_url(),
            "saved_preview": saved_preview,
            "display_defaults": default_winners_display(),
            "change_url": reverse("admin:event_currentprojectschedule_change", args=[schedule.pk]),
            "public_url": _public_schedule_url(schedule),
        }


def save_winners_display(model_admin, request, schedule, form):
    """Apply a validated, confirmed winners display and record the same history for each interface."""
    before_shown, before_stored = schedule.show_winners, schedule.winners_display
    before = normalize_winners_display(before_stored)
    form.apply(schedule)
    changes = describe_changes(before_shown, before, schedule.show_winners, form.display())
    if not changes and schedule.winners_display == before_stored:
        return False
    schedule.save(update_fields=["show_winners", "winners_display", "updated_at"])
    model_admin.log_change(
        request, schedule, "Winners display: " + ("; ".join(changes) or "stored settings normalized")
    )
    return True


def _preview_answer(schedule) -> dict:
    """What the preview shows for ``schedule`` (saved or a draft): its winners payload, the notes for the admin, and the
    synced info its custom HTML can use (the Insert synced info buttons and the table of values)."""
    payload = winners_preview_payload(schedule)
    notes = preview_notes(schedule, payload)
    return {"payload": payload, "notes": notes, "placeholders": placeholder_catalogue(payload)}


def _frontend_url() -> str:
    return (getattr(settings, "FRONTEND_URL", "") or "").rstrip("/")


def _public_schedule_url(schedule) -> str:
    query = "" if schedule.is_active else f"?schedule_id={schedule.pk}"
    return f"{_frontend_url()}/schedule{query}"
