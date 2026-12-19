"""Provider-aware error text: fixed error templates, never ``str(exc)``."""

from django.test import TestCase
from litellm import exceptions as litellm_errors

from apps.system_intelligence.services.agents.providers import ProviderConfigurationError
from apps.system_intelligence.services.agents.providers.error_messages import provider_error_message

from .helpers import ProviderStoreMixin, make_provider

SECRET = "sk-echoed-secret https://internal.example"


def _auth_error():
    return litellm_errors.AuthenticationError(message=SECRET, llm_provider="openai", model="deepseek-chat")


class ProviderErrorFormattingTests(ProviderStoreMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.provider = make_provider()

    def fmt(self, error):
        return provider_error_message(error, f'The AI provider "{self.provider.name}"')

    def test_authentication_error_maps_to_fixed_text(self):
        message = self.fmt(_auth_error())
        self.assertEqual(
            message, 'The AI provider "DeepSeek" rejected the API key. Install a valid key on the AI provider page.'
        )
        self.assertNotIn("sk-echoed", message)

    def test_error_found_in_the_cause_chain(self):
        try:
            try:
                raise litellm_errors.RateLimitError(message=SECRET, llm_provider="openai", model="m")
            except Exception as inner:
                raise RuntimeError("wrapper " + SECRET) from inner
        except RuntimeError as outer:
            message = self.fmt(outer)
        self.assertEqual(
            message, 'The AI provider "DeepSeek" reported a rate limit or exhausted quota. Try again later.'
        )

    def test_unknown_error_gets_generic_text_never_the_exception_text(self):
        message = self.fmt(RuntimeError(SECRET))
        self.assertEqual(
            message, 'The AI provider "DeepSeek" could not complete the request. See server logs for details.'
        )

    def test_configuration_error_and_plain_strings_pass_through(self):
        self.assertEqual(self.fmt(ProviderConfigurationError("Fixed config text.")), "Fixed config text.")
        self.assertEqual(self.fmt("Already formatted."), "Already formatted.")
