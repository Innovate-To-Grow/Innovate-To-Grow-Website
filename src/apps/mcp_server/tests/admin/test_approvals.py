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

    def test_the_inbox_links_to_decisions_or_history_without_rendering_the_payload(self):
        closed = self.make_approval(tool="cms_delete_block", status=Status.DENIED)
        page = self.client.get(CHANGELIST)
        self.assertContains(page, decide_url(self.approval))
        self.assertContains(page, change_url(closed))
        self.assertNotContains(page, decide_url(closed))
        self.assertNotContains(page, ">warning<")
        detail = self.client.get(change_url(self.approval))
        self.assertNotContains(detail, "mcp-technical")
        self.assertContains(detail, "Records to delete")
        self.assertContains(detail, "mcp_server/approval.css")

    def test_a_consumed_decision_does_not_imply_success(self):
        request = self.make_approval(status=Status.USED)
        request.execution_call = McpCallLog.objects.create(
            connection=self.connection, actor=self.owner, tool=request.tool, status="error"
        )
        request.save()
        self.assertContains(self.client.get(CHANGELIST), "Execution failed")
        for url in (decide_url(request), change_url(request)):
            page = self.client.get(url)
            self.assertContains(page, "Execution did not finish successfully")
            self.assertNotContains(page, 'name="decision"')

    def test_ended_grants_leave_the_queue_and_historical_rows_survive_removal(self):
        self.connection.revoke()
        self.assertNotContains(self.client.get(CHANGELIST, {"state": "open"}), decide_url(self.approval))
        ended = self.client.get(CHANGELIST, {"state": "ended"})
        self.assertContains(ended, change_url(self.approval))
        self.assertNotContains(ended, decide_url(self.approval))
        self.connection.delete()
        closed = self.client.get(decide_url(self.approval))
        self.assertContains(closed, "This connection no longer exists")
        self.assertNotContains(closed, 'name="decision"')

    def test_legacy_and_partial_previews_make_limitations_explicit(self):
        cases = (
            ("cms_upload_asset", {"filename": "Sponsor.png", "warning": "Public file"}, "Public file"),
            ("send_sms_campaign", {"name": "Update", "content": "First part…"}, "only an excerpt"),
            ("delete_record", {"would_delete_total": 52, "would_delete": ["One"]}, "Only part of the deletion list"),
            ("update_record", {"form_review": {"changed_fields": ["Team name"]}}, "Team name"),
            ("run_admin_action", {"description": "Close registration", "records": [{"pk": 4}]}, "Close registration"),
            ("sync_project_schedule", {"changes": {"projects": {"added": 2, "deleted": 0}}}, "Projects"),
        )
        for tool, preview, text in cases:
            with self.subTest(tool=tool):
                row = self.make_approval(tool=tool)
                row.preview, row.arguments = preview, {}
                row.save()
                response = self.client.get(decide_url(row))
                self.assertContains(response, text)

    def test_failed_import_receipt_and_invitation_warning_are_owner_only(self):
        self.client.force_login(self.owner)
        row = self.make_approval(tool="execute_admin_operation", status=Status.USED)
        row.preview = {"operation": "members.apply", "receipt": {"status": "stale"}}
        row.save()
        self.assertContains(self.client.get(change_url(row)), "Review the batch outcome")
        invite = self.make_approval(tool="execute_admin_operation")
        invite.preview = {"operation": "authn.AdminInvitation.add", "description": "Add an invitation"}
        invite.arguments = {"parameters": {"values": {"email": "candidate@example.org"}}}
        invite.save()
        page = self.client.get(decide_url(invite))
        self.assertContains(page, "cancels any pending invitations")
        self.assertContains(page, "candidate@example.org")
        self.client.force_login(self.approver)
        self.assertEqual(self.client.get(decide_url(invite)).status_code, 404)
        self.assertNotContains(self.client.get(CHANGELIST), decide_url(invite))

    def test_campaign_link_uses_only_the_local_admin_route_and_a_valid_id(self):
        row = self.make_approval(tool="send_sms_campaign")
        row.preview = {"campaign_id": str(row.pk), "review_in_admin": "https://example.org/untrusted"}
        row.save()
        page = self.client.get(decide_url(row))
        url = reverse("admin:mail_smscampaign_change", args=[row.pk])
        self.assertContains(page, f'href="{url}"')
        self.assertNotContains(page, 'href="https://example.org/untrusted"')
        row.preview["campaign_id"] = "../../untrusted"
        row.save()
        self.assertNotContains(self.client.get(decide_url(row)), "Open current campaign")

    def test_ambiguous_fields_stay_grouped_and_all_effects_remain_in_the_review(self):
        row = self.make_approval(tool="update_record")
        row.preview = {
            "model": "app.Schedule",
            "action": "Move schedule",
            "changes": [{"reason": "Sync the sheet", "fields": ["starts"]}],
        }
        row.arguments = {"pk": "9", "values": {"pk": "10", "name": "Proposed name"}}
        row.save()
        page = self.client.get(decide_url(row))
        for text in ("Move schedule", "Sync the sheet", "Proposed name", ">9<", ">10<"):
            self.assertContains(page, text)

    def test_deactivation_shows_identity_and_both_boolean_values(self):
        row = self.make_approval(tool="update_record")
        row.preview = {
            "model": "authn.Member",
            "member": {"email": "member@example.org", "name": "Alex Doe"},
            "changes": [{"field": "is_active", "from": True, "to": False}],
        }
        row.arguments = {"model": "authn.Member", "values": {"is_active": False}}
        row.save()
        self.assertContains(self.client.get(CHANGELIST), "member@example.org")
        page = self.client.get(decide_url(row))
        for text in ("member@example.org", "Alex Doe", "Yes", "No"):
            self.assertContains(page, text)

    def test_json_encoded_values_use_the_same_labels_and_redaction_as_nested_fields(self):
        row = self.make_approval(tool="sample_operation")
        row.preview = {"planned_change": {"uses_grid": False}}
        row.arguments = {"options": '{"team_name":"Ocean","api_key":"private-value","levels":[1,2]}', "tag": "[Fall]"}
        row.save()
        for url in (decide_url(row), change_url(row)):
            page = self.client.get(url)
            for text in ("Planned change", "Uses grid", "Team name", "Ocean", "Levels", "[Fall]"):
                self.assertContains(page, text)
            for raw in ("planned_change", "team_name", "private-value", "approval-arguments", "<pre"):
                self.assertNotContains(page, raw)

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
