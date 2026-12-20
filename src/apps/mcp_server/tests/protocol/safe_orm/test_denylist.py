"""The shared safe-ORM denylist keeps every MCP server table away from the assistant, read and write.

Connections, authorization requests and codes are grants (a written one hands an AI client an Admin's access), and so
are approvals (a written one would approve a destructive call without an Admin); tokens are bearer secrets, and the
call log and changes are the audit trail whose snapshots hold full rows of whatever a tool touched. Only the token
tables match a denied name part, so each model must be listed.
"""

from django.apps import apps
from django.test import SimpleTestCase, tag

from apps.core.services.db_tools.safe_orm import DENIED_MODEL_LABELS, ActionRequestError, is_model_denied, resolve_model


@tag("safe_orm")
class McpServerDenylistTest(SimpleTestCase):
    def _models(self):
        return list(apps.get_app_config("mcp_server").get_models(include_auto_created=True))

    def test_every_mcp_server_model_is_listed(self):
        labels = {model._meta.label_lower for model in self._models()}

        self.assertIn("mcp_server.mcpchange", labels)
        self.assertIn("mcp_server.mcpapproval", labels)
        self.assertEqual(labels - DENIED_MODEL_LABELS, set())

    def test_the_assistant_refuses_them_read_and_write(self):
        for model in self._models():
            for write, access in ((False, "Read"), (True, "Write")):
                with self.subTest(model=model._meta.label, write=write):
                    self.assertTrue(is_model_denied(model, write=write))
                    with self.assertRaises(ActionRequestError) as error:
                        resolve_model("mcp_server", model.__name__, write=write)
                    self.assertEqual(str(error.exception), f"{access} access is not allowed for {model._meta.label}.")
