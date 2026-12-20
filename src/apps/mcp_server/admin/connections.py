"""Site Settings → MCP Connections: every AI client an Admin approved, and the switch that ends it.

A connection is created only on the consent page (OAuth), so there is no "add" here and nothing secret to show: its
tokens are separate tables that are never registered in the admin. Any Admin may view and revoke every connection;
revoking ends every token the client holds at once. "Owner now" shows the owner's account today: deactivating it,
removing its Admin access or changing its password revokes its connections (``services.owners``).
"""

from urllib.parse import urlsplit

from django.contrib import admin, messages
from django.http import HttpResponseNotAllowed, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from unfold.decorators import action, display

from apps.core.admin import ReadOnlyModelAdmin
from apps.mcp_server.models import McpConnection

from .display import NoExportMixin, pretty_json_html

REVOKE_REASON = "Revoked in I2G Admin"
ACCESS_COLORS = {"read": "info", "write": "warning", "full": "danger"}


class ConnectionStatusFilter(admin.SimpleListFilter):
    title = "status"
    parameter_name = "status"

    def lookups(self, request, model_admin):
        return [("active", "Active"), ("expired", "Expired"), ("revoked", "Revoked")]

    def queryset(self, request, queryset):
        now = timezone.now()
        if self.value() == "active":
            return queryset.filter(revoked_at__isnull=True, expires_at__gt=now)
        if self.value() == "expired":
            return queryset.filter(revoked_at__isnull=True, expires_at__lte=now)
        if self.value() == "revoked":
            return queryset.filter(revoked_at__isnull=False)
        return queryset


@admin.register(McpConnection)
class McpConnectionAdmin(NoExportMixin, ReadOnlyModelAdmin):
    list_display = (
        "name",
        "owner",
        "owner_state",
        "client",
        "access_badge",
        "status_badge",
        "expires_at",
        "last_used_at",
        "created_at",
    )
    list_filter = ("access_level", "allow_delivery", "allow_sheet_sync", ConnectionStatusFilter)
    list_select_related = ("owner",)
    search_fields = ("name", "client_name", "owner__contact_emails__email_address")
    ordering = ("-created_at",)
    actions = ["revoke_selected"]
    actions_list = ["connect_client"]
    actions_detail = ["revoke_connection"]
    exclude = ("last_client_info",)
    readonly_fields = ("status_badge", "owner_state", "client_info", "call_log_link", "approvals_link")

    @display(description="Client")
    def client(self, obj):
        return format_html("{}<br><small>{}</small>", obj.client_name or "—", urlsplit(obj.client_id).hostname or "")

    @display(description="Owner now", label=True)
    def owner_state(self, obj):
        """The owner's account today: a grant only works while it is an active Admin (``services.owners``)."""
        if not obj.owner.is_active:
            return "Deactivated", "danger"
        if not obj.owner.is_staff:
            return "Not an Admin", "warning"
        return "Active Admin", "success"

    @display(description="Access", label=True)
    def access_badge(self, obj):
        label = obj.get_access_level_display()
        if obj.allow_delivery and obj.access_level == McpConnection.AccessLevel.FULL:
            return f"{label} + campaign sends and sheet sync", "danger"
        return label, ACCESS_COLORS.get(obj.access_level, "info")

    @display(description="Status", label=True)
    def status_badge(self, obj):
        if obj.is_revoked:
            return "Revoked", "danger"
        if obj.is_expired:
            return "Expired", "warning"
        return "Active", "success"

    @display(description="Last client info")
    def client_info(self, obj):
        return pretty_json_html(obj.last_client_info or {})

    @display(description="Call log")
    def call_log_link(self, obj):
        url = reverse("admin:mcp_server_mcpcalllog_changelist") + f"?connection__id__exact={obj.pk}"
        return format_html(
            '<a href="{}" class="text-primary-600">{} call(s) — open the call log</a>', url, obj.calls.count()
        )

    @display(description="Approvals")
    def approvals_link(self, obj):
        url = reverse("admin:mcp_server_mcpapproval_changelist") + f"?connection__id__exact={obj.pk}"
        return format_html(
            '<a href="{}" class="text-primary-600">{} approval request(s) — open them</a>', url, obj.approvals.count()
        )

    @admin.action(description="Revoke selected connections")
    def revoke_selected(self, request, queryset):
        count = sum(connection.revoke(by=request.user, reason=REVOKE_REASON) for connection in queryset)
        self.message_user(request, f"Revoked {count} connection(s).", messages.SUCCESS)

    @action(description="Connect an AI client", url_path="connect-client", icon="add_link")
    def connect_client(self, request):
        return HttpResponseRedirect(reverse("admin:mcp_server_connect"))

    @action(description="Revoke", url_path="revoke", icon="block")
    def revoke_connection(self, request, object_id):
        """GET asks to confirm; only the POST (CSRF-checked) revokes."""
        connection = get_object_or_404(McpConnection, pk=object_id)
        change_url = reverse("admin:mcp_server_mcpconnection_change", args=[connection.pk])
        if request.method == "POST":
            if connection.revoke(by=request.user, reason=REVOKE_REASON):
                messages.success(request, f'Revoked "{connection}": its client can no longer act.')
            else:
                messages.info(request, f'"{connection}" was already revoked.')
            return HttpResponseRedirect(change_url)
        if request.method not in ("GET", "HEAD"):
            return HttpResponseNotAllowed(["GET", "HEAD", "POST"])
        context = {
            **self.admin_site.each_context(request),
            "title": "Revoke connection",
            "message": "The AI client loses access at once and must be approved again to reconnect.",
            "object_label": str(connection),
            "button": "Revoke",
            "cancel_url": change_url,
        }
        return TemplateResponse(request, "admin/core/confirmation/confirm_post_action.html", context)
