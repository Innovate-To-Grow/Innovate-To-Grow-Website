from unittest.mock import patch

from django.template.loader import render_to_string
from django.test import override_settings

from apps.authn.models import ContactEmail
from apps.authn.services.email.send_email.notification_jobs import NOTIFICATION_EMAIL_JOB_KIND
from apps.core.models import BackgroundJob, EmailServiceConfig
from apps.mcp_server.models import McpCallLog, McpJobLink
from apps.mcp_server.services.tools.delivery.email_check import SUBJECT, TEMPLATE
from apps.mcp_server.tests.admin_tools.delivery.support import DeliveryCase
from apps.mcp_server.tests.helpers import McpTestClient, decide, make_connection, make_token

TOOL = "send_test_email"
CHECKS = "apps.mcp_server.services.tools.delivery.email_check"


class TestEmailTests(DeliveryCase):
    def setUp(self):
        super().setUp()
        patcher = patch(f"{CHECKS}.provider_problem", return_value="")
        self.problem = patcher.start()
        self.addCleanup(patcher.stop)
        ContactEmail.objects.create(
            member=self.admin, email_address="admin@example.com", email_type="primary", verified=True
        )

    def test_queues_one_test_email_to_the_callers_own_primary_address(self):
        result = self.assert_queued(TOOL, {})
        label = EmailServiceConfig.load().get_provider_display()
        self.assertEqual((self.preview["to"], self.preview["sending_method"]), ("a…@example.com", label))
        call = McpCallLog.objects.filter(tool=TOOL).latest("created_at")
        job = BackgroundJob.objects.get()
        self.assertEqual((job.kind, job.dedupe_key), (NOTIFICATION_EMAIL_JOB_KIND, f"mcp-test-email:{call.pk}"))
        self.assertEqual(
            {key: job.payload[key] for key in ("recipient", "subject", "template")},
            {"recipient": "admin@example.com", "subject": SUBJECT, "template": TEMPLATE},
        )
        self.assertEqual(job.payload["context"], {"connection_name": "Test connection", "provider": label})
        self.assertEqual((result["job_id"], result["to"]), (str(job.pk), "a…@example.com"))
        self.assertEqual(result["sending_method"], label)
        self.assertTrue(McpJobLink.objects.filter(call=call, job=job, action=McpJobLink.Action.QUEUED).exists())
        self.assertNotIn("admin@example.com", call.result_summary)
        html = render_to_string(TEMPLATE, job.payload["context"])
        self.assertIn("Test connection", html)
        self.assertIn(label, html)

    def test_refused_without_mail_rights_an_address_or_a_working_sending_method(self):
        self.problem.return_value = "The SMTP server refused admin@example.com"
        message = self.fails(TOOL, {})
        self.assertIn("Cannot send a test email through", message)
        self.assertIn("refused [address]", message)
        self.problem.return_value = ""
        with patch(f"{CHECKS}.user_can_access_app", return_value=False):
            self.assertIn("does not allow you to send test emails", self.fails(TOOL, {}))
        self.fails(TOOL, {"to": "someone@example.com"})  # it takes no address, or any other argument
        with override_settings(BACKGROUND_JOBS_ENABLED=False):
            self.assertIn("Background jobs", self.fails(TOOL, {}))
        ContactEmail.objects.filter(member=self.admin).delete()
        self.assertIn("no primary email address", self.fails(TOOL, {}))
        self.assertFalse(BackgroundJob.objects.exists())

    def test_an_approved_call_checks_again(self):
        decide(self.ok(TOOL, {}), self.admin)
        ContactEmail.objects.filter(member=self.admin).delete()
        self.assertIn("no primary email address", self.fails(TOOL, {}))
        self.assertFalse(BackgroundJob.objects.exists())

    def test_approved_test_email_cannot_follow_a_replaced_address(self):
        decide(self.ok(TOOL, {}), self.admin)
        ContactEmail.objects.filter(member=self.admin).update(email_address="another@example.com")
        self.assertIn("reviewed data changed", self.fails(TOOL, {}))
        self.assertFalse(BackgroundJob.objects.exists())

    def test_only_full_opted_in_connections_see_it(self):
        for grant in ({"access_level": "write", "allow_delivery": True}, {"allow_delivery": False}):
            client = McpTestClient(make_token(make_connection(self.admin, **grant)))
            names = {tool["name"] for tool in client.post("tools/list").json()["result"]["tools"]}
            self.assertNotIn(TOOL, names)
            self.assertTrue(client.call(TOOL, {})["isError"])
        tools = {tool["name"]: tool for tool in self.mcp.post("tools/list").json()["result"]["tools"]}
        self.assertEqual(tools[TOOL]["inputSchema"]["properties"], {})
        hints = tools[TOOL]["annotations"]
        self.assertEqual((hints["readOnlyHint"], hints["destructiveHint"], hints["openWorldHint"]), (False, True, True))
        self.assertFalse(BackgroundJob.objects.exists())
