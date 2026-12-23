from unittest.mock import patch

from django.contrib.admin.models import LogEntry
from django.urls import reverse

from apps.core.models import AWSCredentialConfig, DeliveryRatePolicy, EmailServiceConfig, SMTPProviderConfig
from apps.mail.admin.settings import rates
from apps.mail.admin.settings.admin import test_send
from apps.mcp_server.models import McpApproval
from apps.mcp_server.services.operations.mail import delivery

from ..workflows import EXECUTE, WorkflowTests, args


class DeliveryTests(WorkflowTests):
    def setUp(self):
        super().setUp()
        self.opt_in()
        self.config = EmailServiceConfig.objects.create(
            name="Email", is_active=True, provider="ses", from_email="admin@example.org", from_name="I2G"
        )
        self.aws = AWSCredentialConfig.objects.create(
            name="Mail",
            is_active=True,
            access_key_id="test-key",
            secret_access_key="hidden-part",
            default_region="us-west-2",
            sms_from_number="+12065550000",
            sms_message_template="Your code is {code}.",
        )
        self.smtp = SMTPProviderConfig.objects.create(
            name="SMTP", is_active=True, host="smtp.example.org", port=587, username="mailer", password="test-only"
        )
        self.enterContext(
            patch("botocore.client.BaseClient._make_api_call", side_effect=AssertionError("no AWS calls"))
        )

    def test_browser_and_mcp_switch_provider_with_history(self):
        self.client.force_login(self.admin)
        result = self.inspect("delivery.settings")
        self.assertEqual(result["providers"]["smtp"]["problem"], "")
        self.assertNotIn("hidden-part", str(result))
        self.assertIn("Microsoft Graph", self.refused("delivery.switch", provider="graph"))
        self.apply("delivery.switch", provider="smtp")
        self.config.refresh_from_db()
        self.assertEqual(self.config.provider, "smtp")
        self.client.post(reverse("admin:mail_settings_use_provider", args=["ses"]))
        self.config.refresh_from_db()
        self.assertEqual(self.config.provider, "ses")
        self.assertEqual(LogEntry.objects.filter(user=self.admin, object_id=self.config.pk).count(), 2)
        self.assertIn("already sends", str(self.apply("delivery.switch", provider="ses")))

    def test_configure_preserves_provider_secrets(self):
        self.assertIn("Supply", self.refused("delivery.configure"))
        self.assertIn("Invalid operation", self.refused("delivery.configure", aws={"secret_access_key": "bad"}))
        self.assertIn("Invalid fields", self.refused("delivery.configure", email={"from_email": "bad"}))
        data = {"email": {"provider": "smtp", "from_name": "New"}, "aws": {"default_region": "us-east-1"}}
        result = self.apply("delivery.configure", **data)
        self.assertTrue(result["saved"])
        for obj in (self.config, self.aws, self.smtp):
            obj.refresh_from_db()
        self.assertEqual(self.smtp.password, "test-only")
        self.assertEqual(self.aws.secret_access_key, "hidden-part")
        self.assertEqual(self.aws.default_region, "us-east-1")
        self.assertEqual(self.config.from_name, "New")
        self.assertNotIn("hidden-part", str(McpApproval.objects.latest("created_at").arguments))
        with patch.object(delivery.admin, "_save_delivery_forms", return_value=False):
            self.assertIn("could not activate", self.approved_fails(EXECUTE, args("delivery.configure", **data)))

    def test_test_sends_are_single_approved_and_validate_addresses(self):
        for op, target in (("delivery.test_email", "invalid"), ("delivery.test_sms", "+")):
            self.assertTrue(self.refused(op, recipient=target))
        with (
            patch.object(test_send, "_send_test_email", return_value="SES") as email,
            patch.object(test_send, "_send_test_sms") as sms,
            patch.object(delivery, "clear_origination_number_cache") as clear,
        ):
            self.apply("delivery.test_email", recipient="test@example.org")
            email.assert_called_once()
            self.assertEqual(email.call_args.kwargs["recipient"], "test@example.org")
            self.apply("delivery.test_sms", recipient="2095550200")
            sms.assert_called_once_with(phone_number="+12095550200")
            self.apply("delivery.refresh_numbers")
            clear.assert_called_once()

    def test_delivery_rates_and_ceiling(self):
        result = self.inspect("delivery.rates")
        key = "graph_send"
        current = result["policies"][key]
        self.assertIn("Unknown", self.refused("delivery.rate_policy", channel=key, values={"absent": 1}))
        self.assertIn("manual_rate", self.refused("delivery.rate_policy", channel=key, values={"manual_rate": -2}))
        self.apply("delivery.rate_policy", channel=key, values={"smart_enabled": not current["smart_enabled"]})
        self.assertNotEqual(DeliveryRatePolicy.for_channel(key).smart_enabled, current["smart_enabled"])
        self.assertIn("no limits", self.refused("delivery.rate_action", action="check", channel=key))
        with patch.object(rates, "refresh_discovery", return_value=1) as refresh:
            self.apply("delivery.rate_action", action="check", channel="ses_send")
            refresh.assert_called_once()
        for action, fn in (("reset", "reset_smart"), ("resume", "resume")):
            with patch.object(rates, fn) as apply:
                self.apply("delivery.rate_action", action=action, channel=key)
                apply.assert_called_once_with(key)
        self.assertTrue(LogEntry.objects.filter(user=self.admin, change_message__contains=key).exists())
