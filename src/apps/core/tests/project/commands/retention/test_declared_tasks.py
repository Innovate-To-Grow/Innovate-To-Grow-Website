"""The worker's declared maintenance tasks, in the order it runs them."""

from django.test import SimpleTestCase

from apps.core.management.commands import run_background_worker


class DeclaredMaintenanceTasksTests(SimpleTestCase):
    def test_the_tasks_are_declared_in_this_order(self):
        self.assertEqual(
            [name for name, _task in run_background_worker.MAINTENANCE_TASKS],
            [
                "Retired RSA key purge",
                "Public assistant budget purge",
                "Send verification cleanup",
                "Expired session cleanup",
                "Login failure window purge",
                "Expired token flush",
                "Member import purge",
                "Delivery-rate maintenance",
                "Microsoft Graph certificate expiry check",
                "Email bounce scan scheduling",
                "Email delivery trace scheduling",
                "Bounced address counting",
                "SMS opt-out sync",
                "Email telemetry retention",
                "Helpdesk intake scheduling",
                "Helpdesk ingest scheduling",
                "Helpdesk SLA and auto-close",
                "Helpdesk retention",
                "Inbox poll scheduling",
                "Finished background job purge",
                "MCP cleanup",
                "Dynamic forms cleanup",
            ],
        )
