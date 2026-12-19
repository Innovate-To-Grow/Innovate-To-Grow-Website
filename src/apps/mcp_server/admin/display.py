"""HTML pieces of the MCP admin pages. Every value passes through the redaction in ``services.audit.display`` and
Django's escaping, so a snapshot or an argument never reaches the page raw."""

from django.template.loader import render_to_string
from django.utils.html import format_html

from apps.mcp_server.services.audit.display import describe_change, pretty_json

STATUS_COLORS = {
    "success": "success",
    "error": "danger",
    "denied": "danger",
    "confirm": "info",
    "limited": "warning",
}
REVERSIBILITY_COLORS = {"none": "info", "full": "success", "partial": "warning", "irreversible": "danger"}


def pretty_json_html(value):
    return format_html('<pre class="whitespace-pre-wrap text-xs">{}</pre>', pretty_json(value))


def changes_html(call):
    changes = [{"change": change, "rows": describe_change(change)} for change in call.changes.order_by("created_at")]
    return render_to_string("admin/mcp_server/changes.html", {"changes": changes})
