"""The export request page: ``?form=<uuid>`` for all responses (the form's Responses tab), or a POST from the
responses list with ``scope=selected|filtered`` and ``response_ids``. The selection is frozen when it is submitted.

GET (or a POST without ``format``, e.g. from the responses list's bulk action) shows the format choice; a POST with
``format`` requests the export and opens its page, where the progress updates live.
"""

import json
import uuid

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseNotAllowed, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse

from apps.core.services.background_jobs import jobs_enabled

from ...access import can_use_forms_admin
from ...constants import ExportScope, ResponseStatus
from ...models import DynamicForm, DynamicFormResponse
from ...services.exports import available_formats, request_export
from ...services.exports.requests import EXPORT_DENIED, can_export_any
from ..common import responses_url
from .forms import (
    FORMAT_HELP,
    MAX_RESPONSE_IDS,
    TOO_MANY_IDS,
    ExportRequestForm,
    parse_filter_summary,
    posted_response_ids,
)

TEMPLATE = "admin/dynamic_forms/dynamicformexport/request.html"
QUEUED = "The export was queued. This page shows its progress; download it here when it is ready."
INLINE = "The export is being built now (no background worker runs here). This page shows its progress."


def _chosen_form(user, raw):
    if not raw:
        return None
    try:
        form = DynamicForm.objects.filter(pk=uuid.UUID(str(raw))).first()
    except ValueError:
        form = None
    if form is None:
        raise Http404("No such form.")
    if not can_export_any(user, form):
        raise PermissionDenied(EXPORT_DENIED)
    return form


def _scope_text(form, scope, ids) -> str:
    if scope == ExportScope.ALL:
        if form is None:
            return "All submitted responses of the form you choose."
        count = DynamicFormResponse.objects.filter(form=form, status=ResponseStatus.SUBMITTED).count()
        return f"All {count} submitted response{'s' if count != 1 else ''} at this moment."
    kind = "selected" if scope == ExportScope.SELECTED else "filtered"
    return f"The {len(ids)} {kind} response{'s' if len(ids) != 1 else ''} (only submitted ones are exported)."


def _formats(user, form, chosen) -> list[dict]:
    allowed = {value for value, _label in available_formats(user, form)} if form is not None else None
    return [
        {
            "value": value,
            "label": label,
            "help": FORMAT_HELP[value],
            "available": allowed is None or value in allowed,
            "checked": value == chosen,
        }
        for value, label in ExportRequestForm.base_fields["format"].choices
    ]


def _cancel_url(model_admin, form) -> str:
    if form is not None:
        return responses_url(form.pk)
    return reverse(f"admin:{model_admin.opts.app_label}_{model_admin.opts.model_name}_changelist")


def _render(model_admin, request, export_form, *, form, scope, ids, status=200):
    too_many = len(ids) > MAX_RESPONSE_IDS
    context = {
        **model_admin.admin_site.each_context(request),
        "title": "Export responses",
        "opts": model_admin.opts,
        "export_form": export_form,
        "selected_form": form,
        "scope": scope,
        "scope_text": _scope_text(form, scope, ids),
        "response_ids": [] if too_many else ids,
        "selection_error": TOO_MANY_IDS if too_many else "",
        "formats": _formats(request.user, form, export_form["format"].value()),
        "cancel_url": _cancel_url(model_admin, form),
    }
    return TemplateResponse(request, TEMPLATE, context, status=status)


def _start(request, export_form, ids):
    data = export_form.cleaned_data
    return request_export(
        form=data["form"],
        actor=request.user,
        fmt=data["format"],
        scope=data["scope"],
        response_ids=ids,
        filter_summary=parse_filter_summary(data["filter_summary"]),
    )


def request_view(model_admin, request):
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    if not can_use_forms_admin(request.user):
        raise PermissionDenied
    source = request.POST if request.method == "POST" else request.GET
    form = _chosen_form(request.user, source.get("form"))
    scope = source.get("scope") if source.get("scope") in ExportScope.values else ExportScope.ALL
    ids = posted_response_ids(request.POST) if request.method == "POST" else []
    summary = parse_filter_summary(source.get("filter_summary"))
    initial = {"form": form, "scope": scope, "filter_summary": json.dumps(summary) if summary else ""}
    submitting = request.method == "POST" and "format" in request.POST
    export_form = ExportRequestForm(request.POST if submitting else None, user=request.user, initial=initial)
    if submitting and export_form.is_valid() and len(ids) <= MAX_RESPONSE_IDS:
        try:
            export = _start(request, export_form, ids)
        except (PermissionDenied, ValueError) as exc:
            export_form.add_error(None, str(exc) or EXPORT_DENIED)
        else:
            messages.success(request, QUEUED if jobs_enabled() else INLINE)
            info = (model_admin.opts.app_label, model_admin.opts.model_name)
            return HttpResponseRedirect(reverse("admin:{}_{}_change".format(*info), args=[export.pk]))
    status = 400 if submitting else 200
    return _render(model_admin, request, export_form, form=form, scope=scope, ids=ids, status=status)
