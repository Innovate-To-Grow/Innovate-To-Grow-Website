"""Gmail key install refusals the matrix does not reach: an unsaved config, an active config email does not use, a
provider error that is not a token refusal, a config changed during the test, an install without an actor, and a
failed AWSCURRENT relabel."""

from unittest.mock import patch

from django.contrib.admin.models import LogEntry
from django.test import TestCase

from apps.core.models import GmailApiProviderConfig
from apps.core.services.aws.provider_outcomes import PROVIDER_OUTCOME_PERMANENT
from apps.core.services.credential_store import CredentialStoreError
from apps.core.services.email.gmail.key import install
from apps.core.services.email.gmail.key.install import KeyChangeError
from apps.core.services.email.gmail.service_account.parsing import parse_key
from apps.core.services.email.sending.exceptions import EmailDeliveryError
from apps.core.tests.gmail_api_helpers import (
    SUBJECT,
    FakePost,
    key_json,
    make_config,
    make_email_config,
    reset_gmail_state,
    token_error,
    token_response,
)
from apps.core.tests.services.gmail_api.key.test_gmail_key_install import OTHER_ACCOUNT


class InstallEdgeTests(TestCase):
    def setUp(self):
        reset_gmail_state()
        self.config = make_config(active=False, key=False)

    def install(self, *answers, config=None, actor=None, **key_fields):
        self.post = FakePost(*answers).install(self)
        return install.install_key(config or self.config, parse_key(key_json(**key_fields)), actor=actor)

    def test_an_unsaved_config_is_refused_before_any_token_request(self):
        with self.assertRaises(KeyChangeError) as caught:
            self.install(token_response(), config=GmailApiProviderConfig(name="New"))

        self.assertEqual(caught.exception.message, install.SAVE_FIRST)
        self.assertEqual(self.post.calls, [])

    def test_an_active_config_needs_a_token_even_when_email_uses_another_provider(self):
        config = make_config()
        make_email_config(provider="ses")

        with self.assertRaises(KeyChangeError) as caught:
            self.install(token_error("unauthorized_client"), config=config, client_email=OTHER_ACCOUNT)

        self.assertIn("This configuration is active", caught.exception.message)
        config.refresh_from_db()
        self.assertNotEqual(config.service_account_email, OTHER_ACCOUNT)

    def test_a_provider_error_that_is_not_a_token_answer_is_refused_with_its_text(self):
        error = EmailDeliveryError("Gmail answered something odd.", outcome=PROVIDER_OUTCOME_PERMANENT)
        with patch.object(install.auth, "request_token", side_effect=error):
            test = install.check_key(parse_key(key_json()), SUBJECT)
            self.assertEqual((test.outcome, test.describe()), (install.REFUSED, "Gmail answered something odd."))
            with self.assertRaises(KeyChangeError) as caught:
                install.install_key(self.config, parse_key(key_json()))

        self.assertEqual(caught.exception.message, install.NOT_ACCEPTED.format(result="Gmail answered something odd."))
        self.config.refresh_from_db()
        self.assertFalse(self.config.key_configured)

    def test_a_config_changed_while_the_key_was_tested_is_not_pinned(self):
        def flip_meanwhile(parsed, subject):
            GmailApiProviderConfig.objects.filter(pk=self.config.pk).update(service_account_email=OTHER_ACCOUNT)
            return install.TokenTest(install.ISSUED)

        with (
            patch.object(install, "check_key", side_effect=flip_meanwhile),
            self.assertRaises(KeyChangeError) as caught,
        ):
            install.install_key(self.config, parse_key(key_json()))

        self.assertEqual(caught.exception.message, install.CHANGED_MEANWHILE)
        self.config.refresh_from_db()
        self.assertFalse(self.config.key_configured)

    def test_an_install_without_an_actor_logs_but_writes_no_admin_history(self):
        with self.assertLogs(install.logger, "INFO") as logs:
            self.install(token_response())

        self.assertIn("actor=-", logs.output[0])
        self.assertFalse(LogEntry.objects.exists())
        self.config.refresh_from_db()
        self.assertTrue(self.config.key_configured)

    def test_a_relabel_the_store_refuses_only_warns(self):
        store = patch.object(install, "get_store")
        with store as get_store, self.assertLogs(install.logger, "WARNING") as logs:
            get_store.return_value.move_current.side_effect = CredentialStoreError("refused", code="AccessDenied")
            install._relabel("version-1")

        self.assertIn("could not be labelled current: AccessDenied", logs.output[0])
