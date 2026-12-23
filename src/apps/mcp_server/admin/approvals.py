"""Site Settings → MCP Connections → Approvals: destructive calls an AI client asked to make, and what became of them.

A client never approves its own call: a destructive call stores a request here and changes nothing. Only a signed-in
Admin can approve or deny it, on its "Approve or deny" page (``approval_view``), while it is open (ten minutes) and
its connection is live; the client then repeats exactly the same call, which uses the approval once. Each row keeps
the whole trail: the call that asked, who decided and when, and the call that ran.
"""

from django.contrib import admin
from django.utils import timezone
from unfold.decorators import action, display

from apps.core.admin import ReadOnlyModelAdmin
from apps.mcp_server.models import McpApproval

from .approval_view import decision_page
from .display import APPROVAL_COLORS, WorkflowAuditMixin, admin_link, pretty_json_html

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
        ]

    def queryset(self, request, queryset):
        now = timezone.now()
        live = {"status__in": [Status.PENDING, Status.APPROVED]}
        filters = {
            "open": {"status": Status.PENDING, "expires_at__gt": now},
            "approved": {"status": Status.APPROVED, "expires_at__gt": now},
            "used": {"status": Status.USED},
            "denied": {"status": Status.DENIED},
            "lapsed": {**live, "expires_at__lte": now},
        }
        return queryset.filter(**filters[self.value()]) if self.value() in filters else queryset


@admin.register(McpApproval)
class McpApprovalAdmin(WorkflowAuditMixin, ReadOnlyModelAdmin):
    list_display = ("created_at", "tool", "state_badge", "reason", "connection", "decided_by", "expires_at")
    list_filter = (ApprovalStateFilter, "tool", "connection")
    list_select_related = ("connection", "decided_by")
    search_fields = ("tool", "reason")
    ordering = ("-created_at",)
    actions_detail = ["decide"]
    # The detail page uses plain displays: Unfold renders a label=True display tuple literally there.
    fields = (
        "tool",
        "state",
        "reason",
        "connection",
        "request_call_link",
        "preview_display",
        "arguments_display",
        "decided_by",
        "decided_at",
        "expires_at",
        "used_at",
        "execution_call_link",
        "created_at",
    )
    readonly_fields = fields

    @display(description="State", label=True)
    def state_badge(self, obj):
        return obj.state_label(), APPROVAL_COLORS.get("lapsed" if obj.is_lapsed else obj.status, "info")

    @display(description="State")
    def state(self, obj):
        return obj.state_label()

    @display(description="Asked in call")
    def request_call_link(self, obj):
        return admin_link(obj.request_call, "Open the call that asked")

    @display(description="Ran in call")
    def execution_call_link(self, obj):
        return admin_link(obj.execution_call, "Open the call that ran")

    @display(description="What it would do")
    def preview_display(self, obj):
        return pretty_json_html(obj.preview)

    @display(description="Arguments")
    def arguments_display(self, obj):
        return pretty_json_html(obj.arguments)

    def get_actions_detail(self, request, object_id=None):
        actions = super().get_actions_detail(request, object_id)
        approval = self.get_queryset(request).filter(pk=object_id).first() if object_id else None
        if approval is None or not approval.is_open:
            return [item for item in actions if not item.action_name.endswith("decide")]
        return actions

    @action(description="Approve or deny", url_path="decide", icon="gavel")
    def decide(self, request, object_id):
        return decision_page(self, request, object_id)
