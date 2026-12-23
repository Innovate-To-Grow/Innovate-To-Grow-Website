"""The public-key endpoint's hybrid key, the rollback switch, and real sign-in over both schemes."""

import base64
import uuid
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.authn.models import ContactEmail, HybridKEMKeypair, Member, RSAKeypair
from apps.authn.models.security.hybrid_kem_keypair import HYBRID_ALGORITHM
from apps.authn.tests.services.security.hybrid.helpers import seal


def _rsa(public_pem: str, password: str) -> str:
    key = serialization.load_pem_public_key(public_pem.encode())
    oaep = padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None)
    return base64.b64encode(key.encrypt(password.encode(), oaep)).decode()


class PublicKeyHybridTests(APITestCase):
    def setUp(self):
        cache.clear()
        RSAKeypair.objects.all().delete()
        HybridKEMKeypair.objects.all().delete()

    def test_advertises_the_active_hybrid_key(self):
        data = self.client.get("/authn/public-key/").data
        keypair = HybridKEMKeypair.objects.get(is_active=True)
        self.assertEqual(
            data["kem"],
            {"algorithm": HYBRID_ALGORITHM, "public_key": keypair.public_key, "key_id": str(keypair.key_id)},
        )
        self.assertEqual(len(base64.b64decode(data["kem"]["public_key"])), 1216)
        self.assertNotEqual(data["kem"]["key_id"], data["key_id"])
        uuid.UUID(data["kem"]["key_id"])

    @override_settings(AUTH_PASSWORD_ENCRYPTION="rsa")
    def test_rsa_mode_returns_exactly_the_previous_shape(self):
        data = self.client.get("/authn/public-key/").data
        self.assertEqual(set(data), {"public_key", "key_id"})
        self.assertFalse(HybridKEMKeypair.objects.exists())

    @patch("apps.authn.views.auth.password.public_key.get_kem_public_key", side_effect=RuntimeError("store down"))
    def test_hybrid_failure_still_serves_the_rsa_key(self, _mock):
        with self.assertLogs("apps.authn.views.auth.password.public_key", level="ERROR"):
            response = self.client.get("/authn/public-key/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), {"public_key", "key_id"})


class SignInOverBothSchemesTests(APITestCase):
    def setUp(self):
        cache.clear()
        RSAKeypair.objects.all().delete()
        HybridKEMKeypair.objects.all().delete()
        self.password = "StrongPass123!"
        member = Member.objects.create_user(password=self.password, is_active=True)
        ContactEmail.objects.create(member=member, email_address="pqc@example.com", email_type="primary", verified=True)
        self.keys = self.client.get("/authn/public-key/").data

    def _login(self, password_value: str, key_id: str):
        return self.client.post(
            "/authn/login/", {"email": "pqc@example.com", "password": password_value, "key_id": key_id}, format="json"
        )

    @override_settings(REQUIRE_ENCRYPTED_PASSWORDS=True)
    def test_hybrid_login(self):
        keypair = HybridKEMKeypair.objects.get(is_active=True)
        with self.assertLogs("apps.authn.password_transport", level="INFO") as logs:
            response = self._login(seal(keypair, self.password), self.keys["kem"]["key_id"])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn("access", response.data)
        self.assertIn("scheme=hybrid path=/authn/login/", logs.output[0])

    @override_settings(REQUIRE_ENCRYPTED_PASSWORDS=True)
    def test_rsa_login_from_an_existing_browser_still_works(self):
        with self.assertLogs("apps.authn.password_transport", level="INFO") as logs:
            response = self._login(_rsa(self.keys["public_key"], self.password), self.keys["key_id"])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn("scheme=rsa", logs.output[0])

    @override_settings(REQUIRE_ENCRYPTED_PASSWORDS=True, AUTH_PASSWORD_ENCRYPTION="hybrid_only")
    def test_hybrid_only_refuses_rsa_login(self):
        response = self._login(_rsa(self.keys["public_key"], self.password), self.keys["key_id"])
        self.assertEqual(response.status_code, 400)

    @override_settings(REQUIRE_ENCRYPTED_PASSWORDS=True)
    def test_wrong_hybrid_password_is_the_normal_failure(self):
        keypair = HybridKEMKeypair.objects.get(is_active=True)
        response = self._login(seal(keypair, "WrongPass123!"), self.keys["kem"]["key_id"])
        self.assertIn(response.status_code, (400, 401))
        self.assertNotIn("access", response.data)

    @override_settings(REQUIRE_ENCRYPTED_PASSWORDS=True)
    def test_garbage_hybrid_value_is_a_400_not_a_500(self):
        response = self._login("hpke1:" + "A" * 2000, self.keys["kem"]["key_id"])
        self.assertEqual(response.status_code, 400)
