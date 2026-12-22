"""HTML pieces of the MCP admin pages. Every value passes through the redaction in ``services.audit.display`` and
Django's escaping, so a snapshot or an argument never reaches the page raw."""

from django.db.models import Q
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.html import format_html

from apps.mcp_server.services.audit.display import describe_change, pretty_json

STATUS_COLORS = {
    "success": "success",
    "error": "danger",
    "denied": "danger",
    "approval": "info",
    "limited": "warning",
}
REVERSIBILITY_COLORS = {"none": "info", "full": "success", "partial": "warning", "irreversible": "danger"}
APPROVAL_COLORS = {"pending": "warning", "approved": "info", "denied": "danger", "used": "success", "lapsed": "info"}


def pretty_json_html(value):
    return format_html('<pre class="whitespace-pre-wrap text-xs">{}</pre>', pretty_json(value))


def changes_html(call):
    changes = [{"change": change, "rows": describe_change(change)} for change in call.changes.order_by("created_at")]
    return render_to_string("admin/mcp_server/changes.html", {"changes": changes})


def admin_link(obj, label=None):
    """A link to ``obj``'s page in I2G Admin, or "—" when there is none."""
    if obj is None:
        return "—"
    url = reverse(f"admin:{obj._meta.app_label}_{obj._meta.model_name}_change", args=[obj.pk])
    return format_html('<a href="{}" class="text-primary-600">{}</a>', url, label or str(obj))


class NoExportMixin:
    """No "Export selected data" (``DataExportMixin`` adds it to every admin): the call log and approvals hold
    arguments, previews and results that may carry personal data, and nothing here is offered for download."""

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("export_data", None)
        return actions


class WorkflowAuditMixin(NoExportMixin):
    """Named workflows may carry data subject to per-form and requester-only access."""

    def get_queryset(self, request):
        private = Q(tool__in=["preview_admin_operation", "execute_admin_operation"])
        return super().get_queryset(request).filter(~private | Q(connection__owner=request.user))
