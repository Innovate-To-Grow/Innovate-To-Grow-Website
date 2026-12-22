"""Site Settings → MCP Connections → Call log: every tool call an AI client made, and the way back from it.

Reads are logged too, so the log answers "what did the assistant look at" as well as "what did it change" (a read
keeps only the shape of its result, never the values it returned). A call that changed rows shows each change field
by field (secrets hidden) and can be rolled back from its page or in bulk; a rollback never overwrites a later edit
unless the Admin ticks "Overwrite later changes". Calls and their changes are kept for ``MCP_AUDIT_RETENTION_DAYS``
(``services.maintenance.purge``), and nothing here can be exported.
"""

from django.contrib import admin, messages
from django.db.models import Q
from unfold.decorators import action, display

from apps.core.admin import ReadOnlyModelAdmin
from apps.mcp_server.models import McpApproval, McpCallLog
from apps.mcp_server.services.audit.rollback import RollbackError, rollback_call

from .display import REVERSIBILITY_COLORS, STATUS_COLORS, WorkflowAuditMixin, admin_link, changes_html, pretty_json_html
from .rollback_view import rollback_page


@admin.register(McpCallLog)
class McpCallLogAdmin(WorkflowAuditMixin, ReadOnlyModelAdmin):
    list_display = (
        "created_at",
        "tool",
        "status_badge",
        "actor",
        "connection",
        "reversibility_badge",
        "rolled_back",
    )
    list_filter = ("status", "reversibility", "tool", "connection", "actor")
    list_select_related = ("actor", "connection")
    search_fields = ("tool", "error_message")
    ordering = ("-created_at",)
    actions = ["roll_back_selected"]
    actions_detail = ["roll_back_call"]
    # The detail page uses the plain choice fields: Unfold renders a label=True display tuple literally there.
    fields = (
        "tool",
        "status",
        "actor",
        "connection",
        "client_name",
        "access",
        "request_ip",
        "duration_ms",
        "arguments_display",
        "approval_link",
        "result_summary",
        "error_message",
        "reversibility",
        "side_effects",
        "rolled_back_at",
        "rolled_back_by",
        "changes_display",
        "created_at",
    )
    readonly_fields = fields

    @display(description="Status", label=True)
    def status_badge(self, obj):
        return obj.get_status_display(), STATUS_COLORS.get(obj.status, "info")

    @display(description="Reversibility", label=True)
    def reversibility_badge(self, obj):
        return obj.get_reversibility_display(), REVERSIBILITY_COLORS.get(obj.reversibility, "info")

    @display(description="Rolled back", boolean=True)
    def rolled_back(self, obj):
        return obj.rolled_back_at is not None

    @display(description="Arguments")
    def arguments_display(self, obj):
        return pretty_json_html(obj.arguments)

    @display(description="Changes")
    def changes_display(self, obj):
        return changes_html(obj)

    @display(description="Approval")
    def approval_link(self, obj):
        """The approval this call asked for, or used."""
        approval = McpApproval.objects.filter(Q(request_call=obj) | Q(execution_call=obj)).first()
        return admin_link(approval, approval and f"{approval} ({approval.state_label().lower()})")

    def get_actions_detail(self, request, object_id=None):
        actions = super().get_actions_detail(request, object_id)
        call = self.get_queryset(request).filter(pk=object_id).first() if object_id else None
        if call is None or not call.can_roll_back:
            return [item for item in actions if not item.action_name.endswith("roll_back_call")]
        return actions

    @action(description="Roll back this call", url_path="rollback", icon="undo")
    def roll_back_call(self, request, object_id):
        return rollback_page(self, request, object_id)

    @admin.action(description="Roll back selected calls")
    def roll_back_selected(self, request, queryset):
        """Newest first, so a later call is undone before an earlier one it built on. Conflicting or irreversible
        calls are skipped (and named), never forced: overwriting needs the call's own rollback page."""
        done, skipped = 0, []
        for call in queryset.order_by("-created_at"):
            try:
                result = rollback_call(call, actor=request.user)
            except RollbackError as exc:
                skipped.append(f"{call.tool} at {call.created_at:%Y-%m-%d %H:%M}: {exc}")
                continue
            if result["rolled_back"]:
                done += 1
            else:
                skipped.append(f"{call.tool} at {call.created_at:%Y-%m-%d %H:%M}: later changes conflict")
        if done:
            self.message_user(request, f"Rolled back {done} call(s).", messages.SUCCESS)
        if skipped:
            self.message_user(request, "Skipped: " + "; ".join(skipped), messages.WARNING)
