"""SNS_REJECT_SIGNATURE_V1: refusing SNS SignatureVersion 1 (RSA PKCS#1 v1.5 over SHA-1) when switched on."""

from unittest.mock import patch

from cryptography.hazmat.primitives import hashes
from django.test import TestCase, override_settings

from apps.mail.services.sns import signature as sns_signature
from apps.mail.services.sns.signature import SnsVerificationError, verify_sns_message

from .test_sns_signature import _make_self_signed_cert, _sign_envelope


class SignatureVersionOneSwitchTests(TestCase):
    """SNS_REJECT_SIGNATURE_V1: off by default (v1 accepted), on refuses SHA-1 envelopes and still accepts v2."""

    def setUp(self):
        sns_signature._CERT_CACHE.clear()
        self.cert_pem, self.key = _make_self_signed_cert()
        patcher = patch.object(sns_signature, "fetch_sns_https", return_value=self.cert_pem)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _envelope(self, version: str) -> dict:
        envelope = {
            "Type": "Notification",
            "MessageId": "m-1",
            "TopicArn": "arn:aws:sns:us-west-2:111122223333:example-topic",
            "Message": "{}",
            "Timestamp": "2026-01-01T00:00:00.000Z",
            "SignatureVersion": version,
            "SigningCertURL": "https://sns.us-west-2.amazonaws.com/SimpleNotificationService-example.pem",
        }
        algo = hashes.SHA256() if version == "2" else hashes.SHA1()  # nosec B303 - test of the SNS v1 format
        return _sign_envelope(envelope, self.key, algo)

    def test_default_accepts_v1(self):
        verify_sns_message(self._envelope("1"))

    @override_settings(SNS_REJECT_SIGNATURE_V1=True)
    def test_switch_refuses_v1_before_fetching_the_certificate(self):
        with self.assertRaisesMessage(SnsVerificationError, "SignatureVersion 1"):
            verify_sns_message(self._envelope("1"))
        sns_signature.fetch_sns_https.assert_not_called()

    @override_settings(SNS_REJECT_SIGNATURE_V1=True)
    def test_switch_still_accepts_v2(self):
        verify_sns_message(self._envelope("2"))
