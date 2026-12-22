"""An open approval request of a full-access call, and the URLs of its pages in MCP Connections → Approvals."""

from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.mcp_server.models import McpApproval, McpCallLog
from apps.mcp_server.tests.helpers import make_admin, make_connection

CHANGELIST = reverse("admin:mcp_server_mcpapproval_changelist")
REASON = "Deletes a record and everything I2G Admin deletes with it."


def decide_url(approval) -> str:
    return reverse("admin:mcp_server_mcpapproval_decide", args=[approval.pk])


def change_url(approval) -> str:
    return reverse("admin:mcp_server_mcpapproval_change", args=[approval.pk])


class ApprovalAdminTestCase(TestCase):
    def setUp(self):
        self.owner = make_admin()
        self.approver = make_admin("approver@example.com")
        self.connection = make_connection(self.owner)
        self.call = McpCallLog.objects.create(
            connection=self.connection, actor=self.owner, tool="delete_record", status="approval"
        )
        self.approval = self.make_approval()
        self.client.force_login(self.approver)

    def make_approval(self, *, status=McpApproval.Status.PENDING, minutes=10, tool="delete_record"):
        return McpApproval.objects.create(
            connection=self.connection,
            tool=tool,
            reason=REASON,
            arguments={"model": "projects.Semester", "pk": "7"},
            arguments_hash="0" * 64,
            preview={"would_delete": ["Semester: 2025-2 Fall"]},
            status=status,
            expires_at=timezone.now() + timedelta(minutes=minutes),
            request_call=self.call,
        )
