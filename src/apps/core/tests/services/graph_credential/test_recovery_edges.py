"""Graph certificate recovery edges: a previous certificate of another Entra app is never restored, a rollback with
no current certificate, and the emergency switch to SES when email is not on Graph."""

from django.test import TestCase

from apps.core.models import AWSCredentialConfig, EmailServiceConfig, MicrosoftGraphCertificate
from apps.core.services.email.graph.credential import recovery
from apps.core.services.email.graph.credential.lifecycle import CertificateChangeError
from apps.core.services.email.graph.credential.recovery import remove_certificates, rollback_certificate
from apps.core.tests.services.graph_credential.test_recovery import SENDER, RecoveryFixtureMixin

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
