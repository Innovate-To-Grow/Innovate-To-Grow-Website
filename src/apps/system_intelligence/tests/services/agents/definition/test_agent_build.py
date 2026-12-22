"""Regression test that constructs a REAL OpenAI Agents SDK tool-free agent.

It guards the defect the mocked unit tests cannot see, because every other test
patches above the ``from agents import ...`` seam: per-call AWS credentials must
reach ``litellm.acompletion`` via ``ModelSettings.extra_args`` instead of mutating
process-global ``os.environ``.

Skipped when ``openai-agents`` is not installed so an SDK-less local checkout still
runs the rest of the suite; CI installs the SDK (requirements pin), so it runs there.
"""

import asyncio
import os
from importlib.util import find_spec
from unittest import skipUnless

from django.test import TestCase

from apps.core.models import AWSCredentialConfig
from apps.system_intelligence.services.agents.invocation.runner import run_tool_free_agent_async
from apps.system_intelligence.tests.services.providers import make_bedrock_provider

_AGENTS_INSTALLED = find_spec("agents") is not None


@skipUnless(_AGENTS_INSTALLED, "openai-agents SDK not installed")
class RealToolFreeAgentTests(TestCase):
    def setUp(self):
        self.provider = make_bedrock_provider()
        self.aws_config = AWSCredentialConfig.objects.create(
            name="AWS",
            is_active=True,
            access_key_id="AKIA-TEST",
            secret_access_key="SECRET-TEST",
            default_region="eu-central-1",
        )

    def test_credentials_reach_litellm_without_mutating_os_environ(self):
        import litellm

        captured: dict = {}

        class _Stop(Exception):
            pass

        async def fake_acompletion(*args, **kwargs):
            captured.update(kwargs)
            raise _Stop("captured")

        original = litellm.acompletion
        litellm.acompletion = fake_acompletion
        removed = {
            key: os.environ.pop(key, None)
            for key in (
                "AWS_ACCESS_KEY_ID",
                "AWS_SECRET_ACCESS_KEY",
                "AWS_REGION_NAME",
                "AWS_REGION",
                "AWS_DEFAULT_REGION",
            )
        }
        try:

            async def go():
                try:
                    await run_tool_free_agent_async(
                        system_text="sys",
                        input_data="hi",
                        aws_config=self.aws_config,
                        provider=self.provider,
                        model_id="us.anthropic.claude-fable-5",
                        max_tokens=64,
                        temperature=0.2,
                    )
                except _Stop:
                    pass

            asyncio.run(go())
        finally:
            litellm.acompletion = original
            for key, value in removed.items():
                if value is not None:
                    os.environ[key] = value

        self.assertEqual(captured.get("model"), "bedrock/us.anthropic.claude-fable-5")
        self.assertIsNone(captured.get("temperature"))
        self.assertEqual(captured.get("aws_access_key_id"), "AKIA-TEST")
        self.assertEqual(captured.get("aws_secret_access_key"), "SECRET-TEST")
        self.assertEqual(captured.get("aws_region_name"), "eu-central-1")
        self.assertNotIn("AWS_ACCESS_KEY_ID", os.environ)
