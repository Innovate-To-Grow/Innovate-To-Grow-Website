"""MCP approvals inbox and history. The signed-in decision happens only on the review page."""

from django.contrib import admin
from django.db.models import Q
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from unfold.decorators import action, display

from apps.core.admin import ReadOnlyModelAdmin
from apps.mcp_server.models import McpApproval
from apps.mcp_server.services.tools.core.approvals import DECISION_URL

from ..views.approval_review import action_title, can_decide, impact, review_context, state_label, target_label
from .approval_view import decision_page
from .display import APPROVAL_COLORS, WorkflowAuditMixin, admin_link

Status = McpApproval.Status


class ApprovalStateFilter(admin.SimpleListFilter):
    title = "state"
    parameter_name = "state"

    def lookups(self, request, model_admin):
        return [
            ("open", "Waiting for an Admin"),
            ("approved", "Approved, not run yet"),
            ("used", "Approved and run"),
            ("denied", "Denied"),
            ("lapsed", "Lapsed"),
            ("ended", "Connection ended"),
        ]

    def queryset(self, request, queryset):
        now = timezone.now()
        live = Q(status__in=[Status.PENDING, Status.APPROVED])
        connected = Q(connection__revoked_at__isnull=True, connection__expires_at__gt=now)
        filters = {
            "open": connected & Q(status=Status.PENDING, expires_at__gt=now),
            "approved": connected & Q(status=Status.APPROVED, expires_at__gt=now),
            "used": Q(status=Status.USED),
            "denied": Q(status=Status.DENIED),
            "lapsed": live & Q(expires_at__lte=now),
            "ended": live & Q(expires_at__gt=now) & ~connected,
        }
        return queryset.filter(filters[self.value()]) if self.value() in filters else queryset


@admin.register(McpApproval)
class McpApprovalAdmin(WorkflowAuditMixin, ReadOnlyModelAdmin):
    list_display = ("request_link", "state_badge", "effect", "connection", "expires_at", "created_at")
    list_display_links = ("created_at",)
    list_filter = (ApprovalStateFilter, "tool", "connection")
    list_select_related = ("connection", "decided_by", "execution_call")
    search_fields = ("tool", "reason")
    ordering = ("-created_at",)
    actions_detail = ["decide"]
    # The detail page uses plain displays: Unfold renders a label=True display tuple literally there.
    fields = (
        "preview_display",
        "connection",
        "request_call_link",
        "decided_by",
        "decided_at",
        "expires_at",
        "used_at",
        "execution_call_link",
        "created_at",
    )
    readonly_fields = fields

    class Media:
        css = {"all": ("mcp_server/approval.css",)}

    @display(description="Request", ordering="tool")
    def request_link(self, obj):
        pending = can_decide(obj)
        url = reverse(DECISION_URL if pending else "admin:mcp_server_mcpapproval_change", args=[obj.pk])
        return format_html(
            '<a href="{}" class="mcp-request"><strong>{}</strong><bdi>{}</bdi><span>{} →</span></a>',
            url,
            action_title(obj),
            target_label(obj) or "",
            "Review" if pending else "History",
        )

    @display(description="Impact")
    def effect(self, obj):
        return impact(obj)

    @display(description="State", label=APPROVAL_COLORS)
    def state_badge(self, obj):
        state = state_label(obj)
        if state == "Execution failed":
            return "denied", state
        return ("lapsed" if state in {"Lapsed", "Connection ended"} else obj.status), state

    @display(description="Asked in call")
    def request_call_link(self, obj):
        return admin_link(obj.request_call, "Open the call that asked")

    @display(description="Ran in call")
    def execution_call_link(self, obj):
        return admin_link(obj.execution_call, "Open the call that ran")

    @display(description="Request")
    def preview_display(self, obj):
        return render_to_string(
            "admin/mcp_server/approval_summary.html", {"approval": obj, "review": review_context(obj), "history": True}
        )

    def get_actions_detail(self, request, object_id=None):
        actions = super().get_actions_detail(request, object_id)
        approval = self.get_queryset(request).filter(pk=object_id).first() if object_id else None
        if approval is None or not can_decide(approval):
            return [item for item in actions if not item.action_name.endswith("decide")]
        return actions

    @action(description="Review request", url_path="decide", icon="gavel")
    def decide(self, request, object_id):
        return decision_page(self, request, object_id)
