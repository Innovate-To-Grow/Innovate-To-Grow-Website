"""MCP Connections → Approvals list and detail pages, the links to them from a call and a connection, and no export
in any MCP admin (the call log holds what AI clients sent and read)."""

from django.contrib import admin
from django.test import RequestFactory
from django.urls import reverse

from apps.mcp_server.models import McpApproval, McpCallLog, McpConnection

from .approvals_base import CHANGELIST, REASON, ApprovalAdminTestCase, change_url, decide_url

Status = McpApproval.Status


class ApprovalListTests(ApprovalAdminTestCase):
    def test_the_list_shows_each_state_and_filters_by_it(self):
        used = self.make_approval(status=Status.USED, tool="cms_delete_page")
        denied = self.make_approval(status=Status.DENIED, tool="cms_delete_block")
        approved = self.make_approval(status=Status.APPROVED, tool="run_admin_action")
        lapsed = self.make_approval(minutes=-1, tool="update_record")

        response = self.client.get(CHANGELIST)

        self.assertEqual(response.status_code, 200)
        for text in ("Waiting for an Admin", "Approved and run", "Denied", "Approved", "Lapsed", REASON):
            self.assertContains(response, text)
        for state, expected in (
            ("open", self.approval),
            ("used", used),
            ("denied", denied),
            ("approved", approved),
            ("lapsed", lapsed),
        ):
            with self.subTest(state=state):
                listed = self.client.get(CHANGELIST, {"state": state}).context["cl"].result_list
                self.assertEqual(list(listed), [expected])

    def test_the_detail_page_offers_the_decision_only_while_open(self):
        response = self.client.get(change_url(self.approval))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, decide_url(self.approval))
        self.assertContains(response, "Semester: 2025-2 Fall")
        self.assertContains(response, reverse("admin:mcp_server_mcpcalllog_change", args=[self.call.pk]))
        McpApproval.objects.filter(pk=self.approval.pk).update(status=Status.USED)
        self.assertNotContains(self.client.get(change_url(self.approval)), decide_url(self.approval))

    def test_nobody_adds_changes_or_deletes_an_approval(self):
        model_admin = admin.site._registry[McpApproval]
        request = RequestFactory().get(CHANGELIST)
        request.user = self.approver

        allowed = (
            model_admin.has_add_permission(request),
            model_admin.has_change_permission(request, self.approval),
            model_admin.has_delete_permission(request, self.approval),
        )

        self.assertEqual(allowed, (False, False, False))


class LinksAndExportTests(ApprovalAdminTestCase):
    def test_a_call_and_its_connection_link_to_the_approval(self):
        response = self.client.get(reverse("admin:mcp_server_mcpcalllog_change", args=[self.call.pk]))
        self.assertContains(response, change_url(self.approval))
        self.assertContains(response, "(waiting for an admin)")

        response = self.client.get(reverse("admin:mcp_server_mcpconnection_change", args=[self.connection.pk]))
        self.assertContains(response, f"{CHANGELIST}?connection__id__exact={self.connection.pk}")
        self.assertContains(response, "1 approval request(s)")

    def test_no_mcp_admin_offers_an_export(self):
        request = RequestFactory().get(CHANGELIST)
        request.user = self.approver
        for model in (McpApproval, McpCallLog, McpConnection):
            with self.subTest(model=model.__name__):
                self.assertNotIn("export_data", admin.site._registry[model].get_actions(request))
        response = self.client.get(reverse("admin:mcp_server_mcpcalllog_changelist"))
        self.assertNotContains(response, "export_data")
