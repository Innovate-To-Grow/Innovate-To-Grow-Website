"""Tests for the Bedrock clients (runtime, management, CloudWatch) and the AWS config they read."""

from unittest.mock import MagicMock, patch

from django.test import TestCase

from apps.system_intelligence.services.bedrock.clients.exceptions import BedrockError


class ClientsTest(TestCase):
    def test_get_aws_config_raises_when_unconfigured(self):
        from apps.system_intelligence.services.bedrock.clients import get_aws_config

        cfg = MagicMock()
        cfg.is_configured = False
        with self.assertRaises(BedrockError) as cm:
            get_aws_config(cfg)
        self.assertIn("AWS credentials are not configured", str(cm.exception))

    def test_get_aws_config_loads_default(self):
        from apps.system_intelligence.services.bedrock.clients import get_aws_config

        loaded = MagicMock()
        loaded.is_configured = True
        with patch(
            "apps.system_intelligence.services.bedrock.clients._aws.AWSCredentialConfig.load",
            return_value=loaded,
        ):
            self.assertIs(get_aws_config(None), loaded)

    def test_get_client_builds_runtime_client(self):
        from apps.system_intelligence.services.bedrock.clients import get_client

        cfg = MagicMock()
        cfg.is_configured = True
        cfg.region = "us-west-2"
        cfg.access_key_id = "AKIA"
        cfg.secret_access_key = "sek"
        cfg.credentials_secret_arn = ""
        with patch("apps.system_intelligence.services.bedrock.clients._aws.boto3.client", return_value="RT") as boto:
            self.assertEqual(get_client(cfg), "RT")
        boto.assert_called_once_with(
            "bedrock-runtime",
            region_name="us-west-2",
            aws_access_key_id="AKIA",
            aws_secret_access_key="sek",
        )

    def test_get_management_client_builds_bedrock_client(self):
        from apps.system_intelligence.services.bedrock.clients import get_management_client

        cfg = MagicMock()
        cfg.is_configured = True
        cfg.region = "eu-west-1"
        cfg.access_key_id = "AKIA"
        cfg.secret_access_key = "sek"
        cfg.credentials_secret_arn = ""
        with patch("apps.system_intelligence.services.bedrock.clients._aws.boto3.client", return_value="MGMT") as boto:
            self.assertEqual(get_management_client(cfg), "MGMT")
        boto.assert_called_once_with(
            "bedrock",
            region_name="eu-west-1",
            aws_access_key_id="AKIA",
            aws_secret_access_key="sek",
        )

    def test_get_cloudwatch_client_builds_cloudwatch_client(self):
        from apps.system_intelligence.services.bedrock.clients import get_cloudwatch_client

        cfg = MagicMock()
        cfg.is_configured = True
        cfg.region = "us-west-2"
        cfg.access_key_id = "AKIA"
        cfg.secret_access_key = "sek"
        cfg.credentials_secret_arn = ""
        with patch("apps.system_intelligence.services.bedrock.clients._aws.boto3.client", return_value="CW") as boto:
            self.assertEqual(get_cloudwatch_client(cfg), "CW")
        # Never Cost Explorer ("ce") -- CloudWatch reads only.
        boto.assert_called_once_with(
            "cloudwatch",
            region_name="us-west-2",
            aws_access_key_id="AKIA",
            aws_secret_access_key="sek",
        )


# ---------- converse (non-streaming) ----------


# ---------- stream_parser ----------


# ---------- streaming ----------
