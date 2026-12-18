"""Admin URLs of the dynamic forms pages and a helper to render an intermediate admin page."""

from urllib.parse import urlencode

from django.template.response import TemplateResponse
from django.urls import NoReverseMatch, reverse

# Track I's export request page (``?form=<uuid>`` preselects the form); the path is the fallback while it is absent.
EXPORT_REQUEST_NAME = "admin:dynamic_forms_dynamicformexport_request"
EXPORT_REQUEST_PATH = "/admin/dynamic_forms/dynamicformexport/request/"
CONFIRM_TEMPLATE = "admin/dynamic_forms/dynamicform/confirm.html"


def form_change_url(form_pk) -> str:
    return reverse("admin:dynamic_forms_dynamicform_change", args=[form_pk])


def form_tool_url(form_pk, name: str) -> str:
    """One of the form's own pages (``publish``, ``close``, ``access``...)."""
    return reverse(f"admin:dynamic_forms_dynamicform_{name}", args=[form_pk])


def responses_url(form_pk=None) -> str:
    base = reverse("admin:dynamic_forms_dynamicformresponse_changelist")
    if form_pk is None:
        return base
    return f"{base}?{urlencode({'form__id__exact': str(form_pk)})}"


def response_change_url(response_pk) -> str:
    return reverse("admin:dynamic_forms_dynamicformresponse_change", args=[response_pk])


def export_request_url(form_pk=None) -> str:
    try:
        base = reverse(EXPORT_REQUEST_NAME)
    except NoReverseMatch:
        base = EXPORT_REQUEST_PATH
    if form_pk is None:
        return base
    return f"{base}?{urlencode({'form': str(form_pk)})}"


def render_page(request, model_admin, template: str, *, title: str, obj=None, status: int = 200, **context):
    """An admin page in the site's frame (sidebar, breadcrumbs) for ``model_admin``'s model."""
    page = {
        **model_admin.admin_site.each_context(request),
        "title": title,
        "opts": model_admin.opts,
        "original": obj,
        "object_label": str(obj) if obj is not None else "",
        **context,
    }
    return TemplateResponse(request, template, page, status=status)


def confirm_page(request, model_admin, obj, *, title: str, button: str, status: int = 200, **context):
    """The confirmation page of an object tool: what will happen, then a POST button (CSRF) and Cancel.

    Optional context: ``paragraphs`` (texts), ``facts`` (label/value pairs), ``errors`` (texts), ``hidden``
    (name/value pairs posted with the button), ``alternatives`` (``{"url", "title"}`` links), ``danger`` (red
    button). ``button=""`` shows no button (the action is not possible; the page explains why)."""
    if "cancel_url" not in context:
        context["cancel_url"] = form_change_url(obj.pk) if obj is not None and obj.pk else ""
    return render_page(
        request, model_admin, CONFIRM_TEMPLATE, title=title, obj=obj, status=status, button=button, **context
    )
