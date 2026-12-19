"""Two-step confirmation: a destructive tool previews first and runs only with a fresh code for the same call."""

from datetime import timedelta

from django.utils import timezone

from apps.mcp_server.models import McpCallLog, McpConfirmation
from apps.mcp_server.tests.helpers import McpTestClient, make_connection, make_token

from .base import RunnerTestCase
from .tools import DESTROY, RENAME, registered

Status = McpCallLog.Status


class ConfirmationTests(RunnerTestCase):
    def preview(self, name="Eve", client=None):
        result = (client or self.mcp).call("destroy", {"name": name})
        self.assertFalse(result["isError"])
        return result["structuredContent"]

    def test_the_first_call_previews_changes_nothing_and_returns_a_code(self):
        preview = self.preview()

        self.assertEqual(preview["status"], "confirmation_required")
        self.assertEqual(preview["preview"], {"would_rename": "Eve"})
        self.assertTrue(preview["confirmation_code"].startswith("confirm_"))
        self.assertEqual(preview["expires_in_seconds"], 600)
        self.assertIn("Nothing has changed yet", preview["next_step"])
        self.assertEqual(self.first_name(), "Ada")
        call = self.last_call()
        self.assertEqual(call.status, Status.CONFIRMATION_REQUIRED)
        self.assertIn("would_rename", call.result_summary)
        self.assertNotIn(preview["confirmation_code"], call.result_summary)
        stored = McpConfirmation.objects.get()
        self.assertNotEqual(stored.code_hash, preview["confirmation_code"])

    def test_the_code_with_the_same_arguments_runs_the_tool_once(self):
        code = self.preview()["confirmation_code"]

        result = self.mcp.call("destroy", {"name": "Eve", "confirmation_code": code})

        self.assertEqual(result["structuredContent"], {"renamed": "Eve"})
        self.assertEqual(self.first_name(), "Eve")
        call = self.last_call()
        self.assertEqual(call.status, Status.SUCCESS)
        self.assertEqual(call.arguments, {"name": "Eve"})
        self.assertIsNotNone(McpConfirmation.objects.get().used_at)

        again = self.mcp.call("destroy", {"name": "Eve", "confirmation_code": code})
        self.assertTrue(again["isError"])
        self.assertIn("already used or has expired", again["content"][0]["text"])

    def assert_refused(self, arguments, message, tool="destroy", client=None):
        result = (client or self.mcp).call(tool, arguments)
        self.assertTrue(result["isError"])
        self.assertIn(message, result["content"][0]["text"])
        self.assertEqual(self.first_name(), "Ada")
        self.assertEqual(self.last_call().status, Status.ERROR)

    def test_a_wrong_code_is_refused(self):
        self.preview()
        self.assert_refused({"name": "Eve", "confirmation_code": "confirm_wrong"}, "not valid for this call")

    def test_an_expired_code_is_refused(self):
        code = self.preview()["confirmation_code"]
        McpConfirmation.objects.update(expires_at=timezone.now() - timedelta(seconds=1))

        self.assert_refused({"name": "Eve", "confirmation_code": code}, "already used or has expired")

    def test_a_code_for_other_arguments_is_refused(self):
        code = self.preview()["confirmation_code"]

        self.assert_refused({"name": "Mallory", "confirmation_code": code}, "arguments differ")
        # The refusal rolls the call's transaction back, so the code still confirms only what was previewed.
        self.assertIsNone(McpConfirmation.objects.get().used_at)
        self.assertFalse(self.mcp.call("destroy", {"name": "Eve", "confirmation_code": code})["isError"])

    def test_a_code_for_another_tool_is_refused(self):
        code = self.preview()["confirmation_code"]
        tool = DESTROY.__class__(**{**DESTROY.__dict__, "name": "destroy_too"})

        with registered(DESTROY, RENAME, tool):
            self.assert_refused({"name": "Eve", "confirmation_code": code}, "not valid for this call", "destroy_too")

    def test_a_code_from_another_connection_is_refused(self):
        code = self.preview()["confirmation_code"]
        other = McpTestClient(make_token(make_connection(self.owner)))

        self.assert_refused({"name": "Eve", "confirmation_code": code}, "not valid for this call", client=other)
        self.assertIsNone(McpConfirmation.objects.get().used_at)
