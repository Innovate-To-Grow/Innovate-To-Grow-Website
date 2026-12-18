"""The CMS ``dynamic_form`` block's extension: validates the form reference and feeds the page editor's form picker.

cms never imports this app; ``DynamicFormsConfig.ready()`` registers the extension through cms's registry. Block data
holds only ``form_slug`` and presentation options. Validation checks existence only (any lifecycle state), so closing
or archiving a form never makes the pages that place it unsaveable; the live page shows the form as unavailable.
"""

from urllib.parse import urlencode

from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.urls import NoReverseMatch, reverse

from ...constants import BLOCK_TYPE, ResponseStatus

NOT_FOUND_MESSAGE = (
    "No dynamic form found with slug '{slug}'. Create it under CMS > Dynamic Forms first, or import it before "
    "importing this page."
)
ADD_URL = "/admin/dynamic_forms/dynamicform/add/"
OPTIONS_URL = "/admin/dynamic_forms/dynamicform/picker-options/"
CHANGE_URL = "/admin/dynamic_forms/dynamicform/{pk}/change/"
RESPONSES_URL = "/admin/dynamic_forms/dynamicformresponse/"
PREVIEW_URL = "/admin/dynamic_forms/dynamicform/preview-definition/"


def _url(name: str, fallback: str, *args) -> str:
    try:
        return reverse(f"admin:{name}", args=args or None)
    except NoReverseMatch:
        return fallback


def validate_block(data) -> None:
    """Raise ``ValidationError`` unless ``data["form_slug"]`` names an existing form."""
    from apps.dynamic_forms.models import DynamicForm

    raw = data.get("form_slug") if isinstance(data, dict) else None
    slug = raw.strip().lower() if isinstance(raw, str) else ""
    if not slug:
        raise ValidationError("Choose a dynamic form for this block.")
    if not DynamicForm.objects.filter(slug=slug).exists():
        raise ValidationError(NOT_FOUND_MESSAGE.format(slug=slug[:80]))


def form_option(form, *, capabilities=frozenset(), submitted=None) -> dict:
    """One form of the picker: what a page editor may see about it (no response data)."""
    from ..lifecycle.status import effective_status

    availability = effective_status(form, submitted_count=submitted)
    responses = None
    if "view_responses" in capabilities:
        base = _url("dynamic_forms_dynamicformresponse_changelist", RESPONSES_URL)
        responses = f"{base}?{urlencode({'form__id__exact': str(form.pk)})}"
    preview = _url("dynamic_forms_dynamicform_preview_definition", PREVIEW_URL)
    return {
        "slug": form.slug,
        "title": form.title,
        "status": availability.status,
        "status_label": availability.label,
        "change_url": _url("dynamic_forms_dynamicform_change", CHANGE_URL.format(pk=form.pk), form.pk),
        "responses_url": responses,
        "preview_url": f"{preview}?{urlencode({'slug': form.slug})}",
    }


def picker_options(request) -> list[dict]:
    """Every form, for the page editor's picker. ``request`` may be ``None`` (no per-user links then); a signed-in
    user who is not an Admin gets nothing."""
    from apps.dynamic_forms.models import DynamicForm, DynamicFormGrant

    from ...access import can_use_forms_admin

    user = getattr(request, "user", None)
    if user is not None and not can_use_forms_admin(user):
        return []
    granted: dict = {}
    if user is not None:
        rows = DynamicFormGrant.objects.filter(member_id=user.pk).values_list("form_id", "capabilities")
        granted = {form_id: frozenset(capabilities or []) for form_id, capabilities in rows}
    forms = DynamicForm.objects.annotate(
        submitted=Count("responses", filter=Q(responses__status=ResponseStatus.SUBMITTED))
    ).order_by("title", "slug")
    return [
        form_option(form, capabilities=granted.get(form.pk, frozenset()), submitted=form.submitted) for form in forms
    ]


def editor_context(request) -> dict:
    return {
        "forms": picker_options(request),
        "add_url": _url("dynamic_forms_dynamicform_add", ADD_URL),
        "options_url": _url("dynamic_forms_dynamicform_picker_options", OPTIONS_URL),
    }


def register_block_extension() -> None:
    """Register the ``dynamic_form`` block extension with cms (idempotent)."""
    from apps.cms.models.content.cms.block_types.extensions import BlockExtension
    from apps.cms.models.content.cms.block_types.extensions import register_block_extension as register

    register(
        BlockExtension(block_type=BLOCK_TYPE, validate=validate_block, normalize=None, editor_context=editor_context)
    )
