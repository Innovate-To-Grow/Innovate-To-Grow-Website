from django.test import override_settings

from apps.mcp_server.models import McpCallLog
from apps.mcp_server.tests.admin_tools.support import AdminToolTestCase


@override_settings(BACKGROUND_JOBS_ENABLED=True)
class DeliveryCase(AdminToolTestCase):
    def setUp(self):
        super().setUp()
        self.connection.allow_delivery = True
        self.connection.save(update_fields=["allow_delivery"])

    def assert_queued(self, tool, arguments):
        result = self.ok(tool, arguments)
        self.assertEqual(result["status"], "queued")
        call = McpCallLog.objects.filter(tool=tool).latest("created_at")
        self.assertEqual(call.reversibility, McpCallLog.Reversibility.IRREVERSIBLE)
        self.assertIn("cannot be undone", call.side_effects)
        return result
