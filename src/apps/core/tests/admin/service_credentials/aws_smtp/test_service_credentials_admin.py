from unittest.mock import MagicMock, patch

from django.contrib.admin.sites import AdminSite
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import TestCase, override_settings
from django.test.client import RequestFactory
from django.urls import reverse

from apps.core.admin.service_credentials.aws_smtp.aws import AWSCredentialConfigAdmin
from apps.core.models import AWSCredentialConfig, GmailAccessAccount
from apps.event.tests.helpers import make_superuser
from apps.system_intelligence.models import DailyAIUsage, SystemIntelligenceConfig
from apps.system_intelligence.tests.services.providers import make_bedrock_provider


@override_settings(ADMIN_REQUIRE_CONFIRMATION=False)
class GmailAccessAccountAdminTests(TestCase):
    def setUp(self):
        self.admin_user = make_superuser()
        self.client.login(username="admin@example.com", password="testpass123")
        self.config = GmailAccessAccount.objects.create(
            name="Primary Gmail Access Account",
            is_active=True,
            imap_host="imap.gmail.com",
            gmail_username="campaigns@ucmerced.edu",
            gmail_password="app-password",
        )

    def test_changelist_shows_gmail_import_config(self):
        response = self.client.get(reverse("admin:core_gmailaccessaccount_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Primary Gmail Access Account")
        self.assertContains(response, "campaigns@ucmerced.edu")

    def test_change_view_updates_gmail_import_config(self):
        response = self.client.post(
            reverse("admin:core_gmailaccessaccount_change", args=[self.config.pk]),
            {
                "name": "Updated Gmail Access Account",
                "is_active": "on",
                "imap_host": "imap.gmail.com",
                "gmail_username": "updated@ucmerced.edu",
                "gmail_password": "new-app-password",
                "show_in_inbox": "on",
                "reply_enabled": "on",
                "smtp_host": "smtp.gmail.com",
                "smtp_port": "587",
                "_save": "Save",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.config.refresh_from_db()
        self.assertEqual(self.config.name, "Updated Gmail Access Account")
        self.assertEqual(self.config.gmail_username, "updated@ucmerced.edu")
        self.assertEqual(self.config.gmail_password, "new-app-password")
        self.assertTrue(self.config.show_in_inbox)
        self.assertTrue(self.config.reply_enabled)
        self.assertEqual((self.config.smtp_host, self.config.smtp_port), ("smtp.gmail.com", 587))
        self.assertTrue(self.config.reply_configured)


class AWSCredentialConfigAdminTests(TestCase):
    def setUp(self):
        self.admin_user = make_superuser()
        self.client.login(username="admin@example.com", password="testpass123")
        self.config = AWSCredentialConfig.objects.create(
            name="AWS",
            is_active=True,
            access_key_id="test-key",
            secret_access_key="test-secret",
            default_region="us-west-2",
        )
        self.chat_config = SystemIntelligenceConfig.objects.create(
            name="System Intelligence",
            provider=make_bedrock_provider(),
            is_active=True,
            model_id="bedrock/new.runtime-model-v1:0",
        )

    def _request(self):
        request = RequestFactory().post("/")
        request.user = self.admin_user
        request.session = self.client.session
        request._messages = FallbackStorage(request)
        return request

    @patch("boto3.client")
    def test_bedrock_test_action_uses_runtime_without_catalog_precheck(self, mock_boto_client):
        mock_runtime = MagicMock()
        mock_runtime.converse.return_value = {
            "usage": {"outputTokens": 2},
            "output": {"message": {"content": [{"reasoningContent": {}}, {"text": "OK"}]}},
        }
        mock_boto_client.return_value = mock_runtime
        model_admin = AWSCredentialConfigAdmin(AWSCredentialConfig, AdminSite())
        request = self._request()

        with patch(
            "apps.system_intelligence.services.bedrock.models.catalog.fetch_models_from_aws", side_effect=AssertionError
        ):
            response = model_admin.test_bedrock_api(request, str(self.config.pk))

        self.assertEqual(response.status_code, 302)
        mock_runtime.converse.assert_called_once()
        usage = DailyAIUsage.objects.get(feature=DailyAIUsage.Feature.TEST)
        self.assertEqual((usage.model_id, usage.output_tokens, usage.invocations), ("new.runtime-model-v1:0", 2, 1))
        self.assertEqual(mock_runtime.converse.call_args.kwargs["modelId"], "new.runtime-model-v1:0")
        self.assertEqual(mock_runtime.converse.call_args.kwargs["inferenceConfig"], {"maxTokens": 1024})
        self.assertTrue(any("test passed" in str(message) for message in request._messages))

    def test_the_model_is_managed_on_system_intelligence_config(self):
        aws_response = self.client.get(reverse("admin:core_awscredentialconfig_change", args=[self.config.pk]))
        with patch("apps.system_intelligence.services.bedrock.get_available_models", return_value=[]):
            system_response = self.client.get(
                reverse("admin:system_intelligence_systemintelligenceconfig_change", args=[self.chat_config.pk])
            )

        self.assertEqual(aws_response.status_code, 200)
        self.assertNotContains(aws_response, "AI Model")
        self.assertEqual(system_response.status_code, 200)
        self.assertContains(system_response, "AI Model")

    def test_change_view_only_renders_aws_credential_fields(self):
        response = self.client.get(reverse("admin:core_awscredentialconfig_change", args=[self.config.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="credentials_secret_arn"')
        self.assertNotContains(response, 'name="access_key_id"')
        self.assertNotContains(response, 'name="secret_access_key"')
        self.assertContains(response, "AWS Region")
        self.assertNotContains(response, "SNS SMS")
        self.assertNotContains(response, 'name="sms_from_number"')
        self.assertNotContains(response, 'name="sms_message_template"')
        self.assertNotContains(response, "SMS Origination Number")
        self.assertNotContains(response, "SMS OTP Message Template")


class SMTPProviderConfigFormTest(TestCase):
    def test_standby_can_replace_active_configuration_without_disabling_it_first(self):
        from apps.core.admin.service_credentials.aws_smtp.smtp import SMTPProviderConfigForm
        from apps.core.models import SMTPProviderConfig

        active = SMTPProviderConfig.objects.create(name="Primary", host="smtp.example.com", is_active=True)
        standby = SMTPProviderConfig.objects.create(name="Standby", host="backup.example.com")
        form = SMTPProviderConfigForm(
            data={
                "name": "Standby",
                "is_active": True,
                "host": "backup.example.com",
                "port": 587,
                "use_tls": True,
                "timeout": 30,
                "username": "",
                "password": "",
            },
            instance=standby,
        )

        self.assertTrue(form.is_valid(), form.errors)
        # Validation alone must leave the working configuration active.
        self.assertEqual(SMTPProviderConfig.load(), active)
        form.save()
        active.refresh_from_db()
        self.assertFalse(active.is_active)
        self.assertEqual(SMTPProviderConfig.load(), standby)
        self.assertEqual(SMTPProviderConfig.objects.filter(is_active=True).count(), 1)

    def test_existing_password_is_not_rendered_and_blank_preserves_it(self):
        from apps.core.admin.service_credentials.aws_smtp.smtp import SMTPProviderConfigForm
        from apps.core.models import SMTPProviderConfig

        config = SMTPProviderConfig.objects.create(
            name="SMTP", host="smtp.example.com", username="user", password="stored-secret"
        )
        form = SMTPProviderConfigForm(
            data={
                "name": "SMTP",
                "host": "smtp.example.com",
                "port": 587,
                "use_tls": True,
                "timeout": 30,
                "username": "user",
                "password": "",
            },
            instance=config,
        )

        self.assertNotIn("stored-secret", str(SMTPProviderConfigForm(instance=config)["password"]))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().password, "stored-secret")
