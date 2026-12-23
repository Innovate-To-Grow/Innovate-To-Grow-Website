from unittest.mock import patch

from django.contrib import admin

from apps.mcp_server.models import McpApproval, McpCallLog
from apps.mcp_server.services.operations.framework.registry import OPERATIONS, Plan, register_operation
from apps.mcp_server.services.tools import all_tools
from apps.projects.models import Semester

from .. import make_semester
from . import DESCRIBE, EXECUTE, LIST, PREVIEW, WorkflowTests, args


class DiscoveryTests(WorkflowTests):
    def test_tools_list_matches_authenticated_whoami(self):
        for level in ("read", "write", "full"):
            self.grant(level)
            result = self.mcp.post("tools/list").json()["result"]["tools"]
            identity = self.ok("whoami")
            self.assertEqual(identity["tools"], [row["name"] for row in result])
            self.assertEqual(identity["admin_id"], str(self.admin.pk))
            self.assertEqual(identity["access"], level)
            self.assertEqual(identity["oauth_scopes"], ["mcp"])
            self.assertEqual(EXECUTE in identity["tools"], level == "full")
            perms = self.ok("describe_model", {"model": "projects.Semester"})["effective_permissions"]
            self.assertEqual(perms["change"], level != "read")
            self.assertEqual(perms["delete"], level == "full")
            for row in result:
                tool = next(t for t in all_tools() if t.name == row["name"])
                self.assertEqual(row["annotations"]["readOnlyHint"], tool.access == "read")
        self.assertFalse(identity["allow_delivery"])
        self.opt_in()
        self.assertTrue(self.ok("whoami")["allow_sheet_sync"])

    def test_actions_match_admin_and_permissions(self):
        model = {"model": "projects.Semester"}
        result = self.ok("list_admin_actions", model)
        actions = {a["name"]: a for a in result["actions"]}
        self.assertEqual(actions["delete_selected"]["tool"], "run_admin_action")
        self.assertTrue(actions["publish_selected"]["available"])
        self.grant("read")
        self.assertFalse(self.ok("describe_admin_action", {**model, "action": "publish_selected"})["available"])
        self.assertIn("not available", self.fails("describe_admin_action", {**model, "action": "absent"}))
        self.assertIn("Unknown", self.fails("list_admin_actions", {"model": "unknown.X"}))
        with patch.object(type(admin.site._registry[Semester]), "has_change_permission", return_value=False):
            remaining = self.ok(LIST, model)["operations"]
            self.assertEqual([row["operation"] for row in remaining], ["projects.Semester.export"])
            self.assertFalse(remaining[0]["available"])
            self.assertIn("does not allow", self.fails(DESCRIBE, {"operation": "projects.import"}))

    def test_operations_are_typed_and_cannot_be_called_by_url_or_dotted_path(self):
        self.assertIn("model is required", self.fails(LIST, {"pk": "1"}))
        self.assertIn("no record target", self.fails(DESCRIBE, {"operation": "projects.import", "pk": "1"}))
        for name in ("/admin/", "os.getcwd", "unknown"):
            self.assertIn("Unknown", self.fails(DESCRIBE, {"operation": name}))
            self.assertIn("Unknown", self.fails(PREVIEW, args(name)))
        self.assertIn("Invalid operation parameters", self.refused("projects.publish_all", approved=True))
        self.assertIn("Invalid operation parameters", self.refused("projects.import", publish=1))
        self.assertIn("object", self.fails(PREVIEW, {"operation": "projects.import", "parameters": []}))
        self.assertIn("This is a read", self.refused("campaign.email_preview", pk="1"))
        self.assertFalse(McpApproval.objects.exists())

    def test_discovery_shows_parameter_schema_and_real_admin_form(self):
        self.assertGreater(len(self.ok(LIST)["operations"]), 30)
        items = self.ok(LIST, {"model": "authn.contactemail"})["operations"]
        self.assertIn("authn.ContactEmail.add", [op["operation"] for op in items])
        data = self.ok(DESCRIBE, {"operation": "authn.ContactEmail.add"})
        self.assertFalse(data["parameters"]["additionalProperties"])
        self.assertIn("email_address", [field["name"] for field in data["fields"]])
        self.assertFalse(self.ok(DESCRIBE, {"operation": "tickets.send"})["available"])
        self.assertIn("opt-ins", self.refused("tickets.send", event_id="any"))
        self.assertEqual(McpCallLog.objects.latest("created_at").status, "denied")

    def test_permission_rechecked_after_approval_and_revision_enforced(self):
        from apps.mcp_server.tests.helpers import decide

        row = make_semester()
        call = args("projects.publish_all")
        decide(self.ok(EXECUTE, call), self.admin)
        with patch.object(type(admin.site._registry[Semester]), "has_change_permission", return_value=False):
            self.assertIn("does not allow", self.fails(EXECUTE, call))
        again = self.ok(EXECUTE, call)
        self.assertEqual(again["status"], "approval_required")
        decide(again, self.admin)
        row.year += 1
        row.save()
        self.assertIn("reviewed data changed", self.fails(EXECUTE, call))
        self.assertFalse(Semester.objects.get().is_published)

    def test_service_data_cannot_replace_the_operation_under_review(self):
        name = "test.review"
        register = register_operation(name, "Reviewed operation", "projects.Semester")
        data = {"operation": "nested action", "description": "provider label"}
        with patch.dict(OPERATIONS):
            register(lambda inv: Plan(data, lambda: data))
            preview, result = self.approved(EXECUTE, args(name))
            self.assertEqual(preview["operation"], name)
            self.assertEqual(preview["description"], "Reviewed operation")
            self.assertEqual(result["operation"], name)
            self.assertEqual(McpApproval.objects.get().preview["operation"], name)

    def test_registration_errors_are_fail_closed(self):
        register = register_operation("test.invalid", "Incomplete adapter", "projects.Semester")
        with patch.dict(OPERATIONS):
            register(lambda inv: Plan({}))
            with self.assertRaises(ValueError):
                register(lambda inv: Plan({}))
            self.assertIn("access declaration", self.refused("test.invalid"))
