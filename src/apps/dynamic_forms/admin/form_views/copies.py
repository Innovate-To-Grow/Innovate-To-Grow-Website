"""Duplicate a form, download its design as JSON and import a design file as a new form.

Any Admin may do these (the design is readable by every Admin); the duplicate or imported form is a new draft owned
by the person who made it, with every capability. Responses, files, versions, exports, the schedule and grants are
never copied, exported or imported.
"""

import json

from django import forms
from django.contrib import messages
from django.core.serializers.json import DjangoJSONEncoder
from django.http import HttpResponse, HttpResponseNotAllowed, HttpResponseRedirect
from django.urls import reverse
from django.utils.http import content_disposition_header
from unfold.widgets import UnfoldAdminFileFieldWidget, UnfoldAdminTextInputWidget

from ...services.lifecycle import FormImportError, duplicate_form, export_form, import_form
from ..common import confirm_page, form_change_url, render_page

IMPORT_TEMPLATE = "admin/dynamic_forms/dynamicform/import.html"
MAX_IMPORT_BYTES = 1024 * 1024
UNREADABLE = "The file could not be read. Choose a JSON file exported from Dynamic Forms."


class ImportForm(forms.Form):
    file = forms.FileField(label="Design file (.json)", widget=UnfoldAdminFileFieldWidget)
    slug = forms.CharField(
        label="New slug (optional)",
        required=False,
        max_length=80,
        widget=UnfoldAdminTextInputWidget,
        help_text="Leave blank to keep the slug in the file. It must not be used by another form.",
    )

    def clean_file(self):
        upload = self.cleaned_data["file"]
        if upload.size > MAX_IMPORT_BYTES:
            raise forms.ValidationError("The file is larger than 1 MB.")
        try:
            data = json.loads(upload.read().decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise forms.ValidationError(UNREADABLE) from exc
        if not isinstance(data, dict):
            raise forms.ValidationError(UNREADABLE)
        return data


def _not_allowed(request):
    return request.method not in ("GET", "HEAD", "POST")


def duplicate_view(model_admin, request, form):
    if _not_allowed(request):
        return HttpResponseNotAllowed(["GET", "POST"])
    if request.method == "POST":
        copy = duplicate_form(form, request.user)
        messages.success(request, f"“{copy}” was created as a draft copy. You can edit it below.")
        return HttpResponseRedirect(form_change_url(copy.pk))
    paragraphs = [
        "Creates a new draft with its own identity and a copy of the draft questions and settings.",
        "Responses, files, versions, exports, the schedule and access grants are not copied. You become the owner "
        "of the copy with every capability.",
    ]
    return confirm_page(
        request, model_admin, form, title="Duplicate this form", button="Duplicate", paragraphs=paragraphs
    )


def export_design_view(model_admin, request, form):
    if _not_allowed(request):
        return HttpResponseNotAllowed(["GET", "POST"])
    if request.method == "POST":
        body = json.dumps(export_form(form), cls=DjangoJSONEncoder, ensure_ascii=False, indent=2)
        response = HttpResponse(body.encode("utf-8"), content_type="application/json; charset=utf-8")
        response["Content-Disposition"] = content_disposition_header(True, f"{form.slug}-design.json")
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response
    paragraphs = [
        "Downloads the draft questions and settings as a JSON file that can be imported here or in another "
        "environment (for example before importing a CMS page that places this form).",
        "Responses, files, versions, the schedule and access grants are not included.",
    ]
    return confirm_page(request, model_admin, form, title="Export the design", button="Download", paragraphs=paragraphs)


def _import_errors(exc: FormImportError) -> list[str]:
    lines = []
    for key, texts in exc.errors.items():
        lines += [text if key == "__all__" else f"{str(key).replace('_', ' ').capitalize()}: {text}" for text in texts]
    return lines or [exc.message]


def import_view(model_admin, request):
    if _not_allowed(request):
        return HttpResponseNotAllowed(["GET", "POST"])
    bound = request.method == "POST"
    form = ImportForm(request.POST, request.FILES) if bound else ImportForm()
    errors: list[str] = []
    if bound and form.is_valid():
        data = dict(form.cleaned_data["file"])
        if form.cleaned_data["slug"].strip():
            data["slug"] = form.cleaned_data["slug"]
        try:
            created = import_form(data, request.user)
        except FormImportError as exc:
            errors = [exc.message, *_import_errors(exc)] if exc.errors else [exc.message]
        else:
            messages.success(request, f"“{created}” was imported as a new draft.")
            return HttpResponseRedirect(form_change_url(created.pk))
    return render_page(
        request,
        model_admin,
        IMPORT_TEMPLATE,
        title="Import a dynamic form",
        status=400 if bound else 200,
        import_form=form,
        errors=errors,
        cancel_url=reverse("admin:dynamic_forms_dynamicform_changelist"),
    )
