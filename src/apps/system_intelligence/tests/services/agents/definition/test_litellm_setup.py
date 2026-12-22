"""LiteLLM setup helpers: credential failures stay opaque and optional imports degrade quietly."""

import sys
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.core.models import AWSCredentialConfig
from apps.core.services.aws.credentials import AwsCredentialsError
from apps.system_intelligence.services.agents.definition import litellm as setup
from apps.system_intelligence.services.agents.invocation.errors import SystemIntelligenceAgentError

LOGGER = "apps.system_intelligence.services.agents.litellm"


class BedrockCredentialTests(SimpleTestCase):
    def test_resolver_failure_becomes_agent_error_without_chaining(self):
        config = AWSCredentialConfig(name="AWS", is_active=True, access_key_id="k", secret_access_key="s")
        with (
            patch.object(setup, "resolve_aws_credentials", side_effect=AwsCredentialsError("role assumption failed")),
            self.assertRaisesMessage(SystemIntelligenceAgentError, "role assumption failed") as raised,
        ):
            setup.bedrock_litellm_credentials(config)
        self.assertIsNone(raised.exception.__cause__)
        self.assertTrue(raised.exception.__suppress_context__)

    def test_empty_model_id_is_refused(self):
        with self.assertRaisesMessage(SystemIntelligenceAgentError, "A Bedrock model ID is required"):
            setup.to_litellm_bedrock_model("   ")


class OptionalImportTests(SimpleTestCase):
    def test_tracing_is_skipped_when_agents_sdk_is_missing(self):
        with patch.dict(sys.modules, {"agents": None}), self.assertLogs(LOGGER, level="DEBUG") as logs:
            self.assertIsNone(setup.configure_agents_tracing())
        self.assertIn("tracing configuration skipped", logs.output[0])

    def test_transport_setup_tolerates_missing_litellm_and_aiohttp(self):
        with (
            patch.dict(sys.modules, {"litellm": None, "aiohttp.connector": None, "aiohttp.resolver": None}),
            self.assertLogs(LOGGER, level="DEBUG") as logs,
        ):
            setup.configure_litellm_bedrock_transport()
        output = "\n".join(logs.output)
        self.assertIn("LiteLLM transport configuration skipped", output)
        self.assertIn("aiohttp resolver patch skipped", output)

    def test_transport_setup_disables_aiohttp_transport_when_available(self):
        import litellm

        with (
            patch.object(litellm, "disable_aiohttp_transport", False),
            patch.object(litellm, "use_aiohttp_transport", True),
        ):
            setup.configure_litellm_bedrock_transport()
            self.assertTrue(litellm.disable_aiohttp_transport)
            self.assertFalse(litellm.use_aiohttp_transport)
