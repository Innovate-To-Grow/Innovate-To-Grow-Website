"""Who sees and may call the sheet tools: the read tools at every level, the writes only on a full connection that
opted in to sheet syncs (a separate opt-in, so no earlier grant gains them); and the hints each tool advertises."""

from django.urls import reverse

from apps.mcp_server.models import McpCallLog, McpConnection
from apps.mcp_server.services.tools import all_tools
from apps.mcp_server.tests.helpers import McpTestClient, make_connection, make_token
from apps.mcp_server.tests.oauth.support import make_request

from .support import SheetCase

READS = ("get_member_sheet_status", "preview_schedule_sync", "preview_past_projects_sync", "get_background_job_status")
WRITES = ("sync_member_sheet", "sync_project_schedule", "sync_past_projects", "retry_background_job")
HINTS = {  # readOnly, destructive, idempotent, openWorld
    "get_member_sheet_status": (True, False, True, False),
    "preview_schedule_sync": (True, False, True, True),
    "preview_past_projects_sync": (True, False, True, True),
    "get_background_job_status": (True, False, True, False),
    "sync_member_sheet": (False, True, False, True),
    "sync_project_schedule": (False, True, False, True),
    "sync_past_projects": (False, True, False, True),
    "retry_background_job": (False, True, False, True),
}


class SheetAccessTests(SheetCase):
    def names(self, client):
        return {tool["name"] for tool in client.post("tools/list").json()["result"]["tools"]}

    def test_there_are_36_tools_and_the_writes_need_the_opt_in(self):
        self.assertEqual(len(all_tools()), 36)
        self.assertLessEqual(set(READS + WRITES), self.names(self.mcp))
        for kwargs in ({}, {"allow_delivery": True}, {"access_level": "write", "allow_sheet_sync": True}):
            client = McpTestClient(make_token(make_connection(self.admin, **kwargs)))
            names = self.names(client)
            self.assertLessEqual(set(READS), names)
            for write in WRITES:
                self.assertNotIn(write, names)
                result = client.call(write, {})
                self.assertTrue(result["isError"])
                self.assertIn("Google Sheet syncs", result["content"][0]["text"])
                self.assertEqual(McpCallLog.objects.latest("created_at").status, McpCallLog.Status.DENIED)
        read_only = McpTestClient(make_token(make_connection(self.admin, access_level="read")))
        self.assertEqual(set(READS) & self.names(read_only), set(READS))

    def test_annotations_describe_each_tool(self):
        tools = {tool["name"]: tool for tool in self.mcp.post("tools/list").json()["result"]["tools"]}
        for name, expected in HINTS.items():
            hints = tools[name]["annotations"]
            actual = (hints["readOnlyHint"], hints["destructiveHint"], hints["idempotentHint"], hints["openWorldHint"])
            self.assertEqual(actual, expected, name)
            schema = tools[name]["inputSchema"]
            self.assertFalse(schema["additionalProperties"])
            self.assertNotIn("confirmation_code", schema["properties"])
            for forbidden in ("sheet_id", "url", "spreadsheet", "payload", "kind"):
                self.assertNotIn(forbidden, schema["properties"])

    def test_a_non_admin_owner_is_refused(self):
        self.admin.is_staff = False
        self.admin.save()
        response = self.mcp.post("tools/call", {"name": "get_member_sheet_status", "arguments": {}})
        self.assertEqual(response.status_code, 401)

    def test_no_tool_ever_runs_without_its_admin_permission(self):
        from unittest.mock import patch

        base = "apps.core.admin.common.base.BaseModelAdmin"
        some_id = "8f1b6d8e-1c5f-4b0e-9a37-3e3c6c8a3a11"
        writes = {
            "sync_member_sheet": {"revision": "x"},
            "sync_project_schedule": {"schedule_id": some_id, "revision": "x"},
            "sync_past_projects": {"config_id": some_id, "revision": "x"},
            "retry_background_job": {"job_id": some_id, "revision": "x"},
        }
        with (
            patch(f"{base}.has_view_permission", return_value=False),
            patch(f"{base}.has_change_permission", return_value=False),
        ):
            for tool in READS:
                arguments = {"job_id": some_id} if "job" in tool else {}
                self.assertIn("does not allow", self.fails(tool, arguments))
            for tool, arguments in writes.items():  # refused before any row is looked up
                self.assertIn("does not allow", self.fails(tool, arguments))
        with patch(f"{base}.has_delete_permission", return_value=False):
            self.assertIn("delete this project", self.fails("sync_past_projects", writes["sync_past_projects"]))


class ConsentOptInTests(SheetCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)
        self.url = reverse("mcp_server:consent", args=[make_request().pk])
        self.approve = {"decision": "approve", "name": "Claude", "duration": "8h", "allow_sheet_sync": "on"}

    def test_the_opt_in_needs_full_access_and_is_off_by_default(self):
        response = self.client.post(self.url, {**self.approve, "access_level": "write"})
        self.assertContains(response, "Choose full access", status_code=400)
        response = self.client.post(self.url, {**self.approve, "access_level": "full"})
        self.assertEqual(response.status_code, 200)
        connection = McpConnection.objects.exclude(pk=self.connection.pk).get()
        self.assertTrue(connection.allow_sheet_sync)
        self.assertFalse(connection.allow_delivery)
        self.assertFalse(McpConnection._meta.get_field("allow_sheet_sync").default)
