"""Limit serialization and lookups to the admin fields visible to the current principal."""

from django.contrib.admin.utils import flatten_fieldsets

from apps.core.services.db_tools.safe_orm import field_output_name

from ...core import PermissionDeniedError
from ..bridge.fields import readable_fields

# These read-only renderers show the stored value, or lead to the editor for that value.
DISPLAY_FIELDS = {
    "cms.customcssrevision": {"css_display": ("css",)},
    "projects.pastprojectshare": {"rows_preview": ("rows",)},
    "event.currentprojectschedule": {"winners_display_summary": ("show_winners", "winners_display", "grand_winners")},
    "mail.emailcampaign": {"exclude_ticket": ("exclude_ticket_id",)},
}


def visible_names(ma, request, obj=None):
    model = ma.model
    shown = set(flatten_fieldsets(ma.get_fieldsets(request, obj)))
    if hasattr(ma, "get_list_display"):
        shown.update(ma.get_list_display(request))
    # Changelist filters expose the stored value even when the column uses a display function (status_badge).
    if hasattr(ma, "get_list_filter"):
        for entry in ma.get_list_filter(request):
            name = entry[0] if isinstance(entry, (list, tuple)) else entry
            if isinstance(name, str) and "__" not in name:
                shown.add(name)
    shown.update((model._meta.pk.name, "created_at", "updated_at"))
    # The design editor exposes these through individual token__... form controls.
    if model._meta.label_lower == "cms.sitesettings" and any(str(k).startswith("token__") for k in shown):
        shown.add("design_tokens")
    for renderer, fields in DISPLAY_FIELDS.get(model._meta.label_lower, {}).items():
        if renderer in shown:
            shown.update(fields)
    shown.difference_update(ma.get_exclude(request, obj) or ())
    return shown


def visible_columns(ma, request, obj=None):
    shown = visible_names(ma, request, obj)
    return {field_output_name(f) for f in readable_fields(ma.model) if f.name in shown}


def check_columns(ma, request, fields, obj=None):
    visible = visible_columns(ma, request, obj)
    if set(fields) - visible:
        raise PermissionDeniedError("A requested field is not visible on this admin page.")
