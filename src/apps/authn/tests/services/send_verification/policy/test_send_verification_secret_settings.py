"""Signing-secret settings fail closed when malformed and rotate without duplicating secrets."""

from django.core.cache import cache
from django.test import TestCase, override_settings

from apps.authn.services.send_verification.rules.config import load_settings
from apps.authn.services.send_verification.rules.exceptions import SendVerificationUnavailable

SECRET_SETTINGS = (
    "SEND_VERIFICATION_HMAC_SECRET",
    "SEND_VERIFICATION_HMAC_KEY_SECRET",
    "SEND_VERIFICATION_HMAC_SECRET_PREVIOUS",
    "SEND_VERIFICATION_HMAC_KEY_SECRET_PREVIOUS",
)


class SendVerificationSecretSettingsTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_non_string_secret_fails_closed(self):
        for name in SECRET_SETTINGS:
            for value in (12345, b"bytes-secret", ["list"]):
                with self.subTest(name=name, value=value), override_settings(**{name: value}):
                    with self.assertRaisesMessage(
                        SendVerificationUnavailable, name.removeprefix("SEND_VERIFICATION_").lower()
                    ):
                        load_settings()

    @override_settings(
        SEND_VERIFICATION_HMAC_SECRET="  current  ",
        SEND_VERIFICATION_HMAC_SECRET_PREVIOUS="current",
        SEND_VERIFICATION_HMAC_KEY_SECRET="key-now",
        SEND_VERIFICATION_HMAC_KEY_SECRET_PREVIOUS="key-before",
    )
    def test_secrets_are_stripped_and_a_repeated_previous_secret_is_not_tried_twice(self):
        config = load_settings()

        self.assertEqual(config.hmac_secrets, ("current",))
        self.assertEqual(config.hmac_key_secrets, ("key-now", "key-before"))

    @override_settings(
        SEND_VERIFICATION_HMAC_SECRET="current",
        SEND_VERIFICATION_HMAC_SECRET_PREVIOUS="before",
        SEND_VERIFICATION_HMAC_KEY_SECRET="",
        SEND_VERIFICATION_HMAC_KEY_SECRET_PREVIOUS="",
    )
    def test_previous_secret_is_tried_after_the_current_one_and_empty_key_secrets_are_dropped(self):
        config = load_settings()

        self.assertEqual(config.hmac_secrets, ("current", "before"))
        self.assertEqual(config.hmac_key_secrets, ())
