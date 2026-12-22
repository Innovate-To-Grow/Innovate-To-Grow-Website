from unittest.mock import patch

from django.test import TestCase

from apps.core.models import (
    AWSCredentialConfig,
    EmailServiceConfig,
    MicrosoftGraphCertificate,
    MicrosoftGraphProviderConfig,
)
from apps.core.services.credential_store import CredentialStoreError
from apps.core.services.email.graph.credential import entra_check, lifecycle, recovery, stored_key
from apps.core.services.email.graph.credential.lifecycle import CertificateChangeError
from apps.core.services.email.graph.credential.recovery import remove_certificates, rollback_certificate
from apps.core.services.email.graph.transport import ConnectFailed, HttpResponse
from apps.core.tests.graph_helpers import CLIENT_ID, TENANT_ID
from apps.core.tests.services.graph_credential.helpers import (
    entra_rejection,
    parsed_certificate,
    stored_versions,
)
from apps.core.tests.services.graph_credential.test_lifecycle import _InstallCase
from apps.core.tests.services.graph_credential.test_recovery import SENDER, RecoveryFixtureMixin


class InstallTests(_InstallCase):
    def test_wrong_tenant_app_or_disabled_app_refuses_before_anything_is_stored(self):
        cases = {
            700016: ("unauthorized_client", "no application with this client ID"),
            90002: ("invalid_request", "does not know this tenant"),
            7000112: ("unauthorized_client", "application is disabled"),
            7000215: ("invalid_client", "rejected this certificate"),
        }
        for number, (error, message) in cases.items():
            with self.subTest(number):
                self.script(token=entra_rejection(number, error))

                with self.assertRaisesMessage(CertificateChangeError, message) as caught:
                    self.install(parsed_certificate()[0])

                self.assertIn(f"AADSTS{number}", str(caught.exception))
                self.assertIn("Nothing was changed", str(caught.exception))
                self.assertEqual(stored_versions(), {})
                self.assertFalse(MicrosoftGraphCertificate.objects.exists())

    def test_a_certificate_entra_does_not_trust_yet_is_installed_on_a_config_that_is_not_sending(self):
        self.script(token=entra_rejection(700027))

        certificate = self.install(parsed_certificate()[0])

        self.assertEqual(certificate.entra_check, entra_check.NOT_TRUSTED)
        self.assertEqual(certificate.entra_check_code, "invalid_client AADSTS700027")

    def test_an_unreachable_entra_still_installs_on_a_config_that_is_not_sending(self):
        self.script(token=ConnectFailed())

        self.assertEqual(self.install(parsed_certificate()[0]).entra_check, entra_check.UNREACHABLE)

    def test_the_sending_config_only_accepts_a_certificate_entra_accepts(self):
        self.config.is_active = True
        self.config.save()
        for label, answer in {
            "not trusted": entra_rejection(700027),
            "unreachable": HttpResponse(503, {}, b""),
        }.items():
            with self.subTest(label):
                self.script(token=answer)

                with self.assertRaisesMessage(CertificateChangeError, lifecycle.ACTIVE_NEEDS_TRUST):
                    self.install(parsed_certificate()[0])

                self.assertEqual(stored_versions(), {})
                self.assertIsNone(self.config.current_certificate)

    def test_a_store_failure_stores_and_pins_nothing(self):
        failure = CredentialStoreError("The credential could not be saved.", code="AccessDeniedException")
        with patch.object(stored_key, "get_store") as get_store_mock:
            get_store_mock.return_value.put.side_effect = failure
            with self.assertRaisesMessage(CertificateChangeError, "could not be stored") as caught:
                self.install(parsed_certificate()[0])

        self.assertIn("AccessDeniedException", str(caught.exception))
        self.assertIsNone(caught.exception.__context__)
        self.assertFalse(MicrosoftGraphCertificate.objects.exists())

    def test_an_application_change_during_the_test_leaves_the_stored_version_unpinned(self):
        stale = MicrosoftGraphProviderConfig.objects.get(pk=self.config.pk)
        MicrosoftGraphProviderConfig.objects.filter(pk=self.config.pk).update(
            client_id="bbbbbbbb-cccc-dddd-eeee-ffffffffffff"
        )

        with self.assertRaisesMessage(CertificateChangeError, lifecycle.APPLICATION_CHANGED):
            self.install(parsed_certificate()[0], config=stale)

        self.assertEqual(len(stored_versions()), 1)  # an orphan nothing reads
        self.assertFalse(MicrosoftGraphCertificate.objects.exists())

    def test_a_config_without_a_saved_application_is_refused(self):
        for config in (MicrosoftGraphProviderConfig(tenant_id=TENANT_ID, client_id=CLIENT_ID), self.unsaved_app()):
            with self.subTest(config=config.tenant_id):
                with self.assertRaisesMessage(CertificateChangeError, lifecycle.APPLICATION_REQUIRED):
                    self.install(parsed_certificate()[0], config=config)
        self.assertEqual(self.fake.requests, [])


# Graph certificate recovery edges: a previous certificate of another Entra app is never restored, a rollback with
State = MicrosoftGraphCertificate.State
OTHER_APP = "99999999-8888-7777-6666-555555555555"


class RecoveryEdgeTests(RecoveryFixtureMixin, TestCase):
    def test_a_previous_certificate_of_another_entra_app_is_not_restored(self):
        MicrosoftGraphCertificate.objects.filter(pk=self.first.pk).update(client_id=OTHER_APP)

        with self.assertRaisesMessage(CertificateChangeError, recovery.PREVIOUS_OTHER_APPLICATION):
            rollback_certificate(self.config)

        self.assertEqual(self.fake.requests, [])
        self.assertEqual(self.states(), {self.first.pk: State.PREVIOUS, self.second.pk: State.CURRENT})

    def test_a_rollback_without_a_current_certificate_only_restores_the_previous_one(self):
        MicrosoftGraphCertificate.objects.filter(pk=self.second.pk).update(state=State.REMOVED)

        restored = rollback_certificate(self.config, actor=self.actor)

        self.assertEqual(restored, self.first)
        self.assertEqual(self.states(), {self.first.pk: State.CURRENT, self.second.pk: State.REMOVED})
        self.assertIsNone(self.config.previous_certificate)

    def test_the_ses_switch_leaves_email_alone_when_it_is_not_on_graph(self):
        AWSCredentialConfig.objects.create(
            name="AWS", is_active=True, access_key_id="AKID", secret_access_key="SECRET", default_region="us-west-2"
        )
        email = EmailServiceConfig.objects.create(name="Mail", is_active=True, provider="ses", from_email=SENDER)

        result = remove_certificates(self.config, reason="Incident", switch_to_ses=True)

        self.assertEqual(result, recovery.RemovalResult(removed=2, provider_switched=False))
        email.refresh_from_db()
        self.assertEqual(email.provider, "ses")

    def test_the_ses_switch_without_any_email_config_switches_nothing(self):
        result = remove_certificates(self.config, reason="Incident", switch_to_ses=True)

        self.assertFalse(result.provider_switched)
        self.assertFalse(EmailServiceConfig.objects.exists())
