"""Choosing the scheme per submitted value, the AUTH_PASSWORD_ENCRYPTION modes, and the per-request scheme log."""

import base64

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from django.test import RequestFactory, TestCase, override_settings
from rest_framework import serializers

from apps.authn.models import HybridKEMKeypair, RSAKeypair
from apps.authn.serializers.shared.encrypted_passwords import (
    RSA_REFUSED,
    decrypt_field,
    decrypt_password_pair,
)
from apps.authn.services.security.hybrid.kem_manager import get_or_create_auth_kem_keypair
from apps.authn.services.security.hybrid.transport_log import client_family
from apps.authn.services.security.rsa.rsa_manager import get_or_create_auth_keypair

from .helpers import seal

LOGGER = "apps.authn.password_transport"
CHROME = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def rsa_encrypt(keypair: RSAKeypair, password: str) -> str:
    public_key = serialization.load_pem_public_key(keypair.public_key_pem.encode())
    oaep = padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None)
    return base64.b64encode(public_key.encrypt(password.encode(), oaep)).decode()


class DispatchTests(TestCase):
    def setUp(self):
        RSAKeypair.objects.all().delete()
        HybridKEMKeypair.objects.all().delete()
        self.rsa = get_or_create_auth_keypair()
        self.kem = get_or_create_auth_kem_keypair()

    def test_hybrid_and_rsa_values_both_decrypt_in_preferred_mode(self):
        self.assertEqual(decrypt_field(seal(self.kem, "Hybrid-Pass-1"), str(self.kem.key_id)), "Hybrid-Pass-1")
        self.assertEqual(decrypt_field(rsa_encrypt(self.rsa, "Rsa-Pass-1"), str(self.rsa.key_id)), "Rsa-Pass-1")

    @override_settings(AUTH_PASSWORD_ENCRYPTION="hybrid_only")
    def test_hybrid_only_refuses_rsa(self):
        with self.assertRaisesMessage(serializers.ValidationError, RSA_REFUSED):
            decrypt_field(rsa_encrypt(self.rsa, "Rsa-Pass-1"), str(self.rsa.key_id))
        self.assertEqual(decrypt_field(seal(self.kem, "Hybrid-Pass-1"), str(self.kem.key_id)), "Hybrid-Pass-1")

    @override_settings(AUTH_PASSWORD_ENCRYPTION="rsa")
    def test_rsa_mode_still_accepts_a_hybrid_value_made_before_the_switch(self):
        self.assertEqual(decrypt_field(seal(self.kem, "Hybrid-Pass-1"), str(self.kem.key_id)), "Hybrid-Pass-1")

    def test_hybrid_value_with_rsa_key_id_is_a_validation_error(self):
        with self.assertRaises(serializers.ValidationError):
            decrypt_field(seal(self.kem, "pw"), str(self.rsa.key_id))

    def test_rsa_value_with_hybrid_key_id_is_a_validation_error(self):
        with self.assertRaises(serializers.ValidationError):
            decrypt_field(rsa_encrypt(self.rsa, "pw"), str(self.kem.key_id))

    @override_settings(REQUIRE_ENCRYPTED_PASSWORDS=True)
    def test_plaintext_still_refused_where_encryption_is_required(self):
        with self.assertRaisesMessage(serializers.ValidationError, "Encrypted password required."):
            decrypt_field("plain-password")

    def test_pair_decrypts_hybrid_fields(self):
        key_id = str(self.kem.key_id)
        attrs = {
            "new_password": seal(self.kem, "Str0ng!Passw0rd"),
            "new_password_confirm": seal(self.kem, "Str0ng!Passw0rd"),
        }
        self.assertEqual(decrypt_password_pair({**attrs, "key_id": key_id}), "Str0ng!Passw0rd")

    def test_pair_reports_the_failing_field(self):
        attrs = {
            "new_password": seal(self.kem, "Str0ng!Passw0rd"),
            "new_password_confirm": "hpke1:garbage",
            "key_id": str(self.kem.key_id),
        }
        with self.assertRaises(serializers.ValidationError) as ctx:
            decrypt_password_pair(attrs)
        self.assertIn("new_password_confirm", ctx.exception.detail)


class SchemeLogTests(TestCase):
    def setUp(self):
        HybridKEMKeypair.objects.all().delete()
        self.kem = get_or_create_auth_kem_keypair()

    def test_one_line_per_request_with_scheme_path_and_coarse_client(self):
        request = RequestFactory().post("/authn/register/", HTTP_USER_AGENT=CHROME, REMOTE_ADDR="203.0.113.9")
        attrs = {
            "new_password": seal(self.kem, "Str0ng!Passw0rd"),
            "new_password_confirm": seal(self.kem, "Str0ng!Passw0rd"),
            "key_id": str(self.kem.key_id),
        }
        with self.assertLogs(LOGGER, level="INFO") as logs:
            decrypt_password_pair(attrs, request=request)
        self.assertEqual(
            logs.output, [f"INFO:{LOGGER}:password_transport scheme=hybrid path=/authn/register/ client=chrome/131"]
        )
        line = logs.output[0]
        for secret in ("203.0.113.9", "Str0ng", str(self.kem.key_id), "hpke1:", "X11"):
            self.assertNotIn(secret, line)

    def test_without_request_and_record_false(self):
        with self.assertLogs(LOGGER, level="INFO") as logs:
            decrypt_field("plain-password")
        self.assertEqual(logs.output, [f"INFO:{LOGGER}:password_transport scheme=plaintext path=- client=-"])
        with self.assertNoLogs(LOGGER, level="INFO"):
            decrypt_field("plain-password", record=False)

    def test_client_family(self):
        cases = {
            CHROME: "chrome/131",
            "Mozilla/5.0 (Windows NT 10.0) AppleWebKit/537.36 Chrome/131.0 Safari/537.36 Edg/131.0": "edge/131",
            "Mozilla/5.0 (Windows NT 10.0; rv:133.0) Gecko/20100101 Firefox/133.0": "firefox/133",
            "Mozilla/5.0 (Macintosh) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Safari/605.1.15": "safari/18",
            "Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 Version/17.6 Mobile/15E148 Safari/604.1": "safari/17",
            "Mozilla/5.0 (Linux; Android 14) SamsungBrowser/26.0 Chrome/122.0 Mobile Safari/537.36": "samsung/26",
            "Mozilla/5.0 Chrome/131.0 Safari/537.36 OPR/116.0": "opera/116",
            "curl/8.5.0": "other",
            "": "other",
        }
        for user_agent, expected in cases.items():
            with self.subTest(user_agent=user_agent):
                self.assertEqual(client_family(user_agent), expected)
