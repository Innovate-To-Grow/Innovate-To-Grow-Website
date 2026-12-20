from django.test import override_settings

from apps.core.models import BackgroundJob
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.tests.admin_tools.support import AdminToolTestCase
from apps.mcp_server.tests.helpers import decide


@override_settings(BACKGROUND_JOBS_ENABLED=True)
class DeliveryCase(AdminToolTestCase):
    def setUp(self):
        super().setUp()
        self.connection.allow_delivery = True
        self.connection.save(update_fields=["allow_delivery"])

    def assert_queued(self, tool, arguments):
        """Both steps: the first call only previews and queues nothing; once an Admin approves, the same call queues."""
        jobs = BackgroundJob.objects.count()
        first = self.ok(tool, arguments)
        self.assertEqual(first["status"], "approval_required")
        self.assertIn("cannot be undone", first["preview"]["action"])
        self.assertEqual(BackgroundJob.objects.count(), jobs)
        self.assertEqual(McpCallLog.objects.latest("created_at").status, McpCallLog.Status.APPROVAL_REQUIRED)
        self.preview = first["preview"]
        self.assertEqual(BackgroundJob.objects.count(), jobs)
        decide(first, self.admin)
        result = self.ok(tool, arguments)
        self.assertEqual(result["status"], "queued")
        call = McpCallLog.objects.filter(tool=tool).latest("created_at")
        self.assertEqual(call.reversibility, McpCallLog.Reversibility.IRREVERSIBLE)
        self.assertIn("cannot be undone", call.side_effects)
        return result
