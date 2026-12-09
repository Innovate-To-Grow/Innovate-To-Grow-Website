"""Decrypting hybrid (``hpke1:``) passwords: round trips, key binding, grace window, malformed input."""

import base64
import uuid
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.authn.models import HybridKEMKeypair
from apps.authn.services import RSADecryptionError
from apps.authn.services.security.hybrid.decryption import (
    HYBRID_PREFIX,
    MAX_HYBRID_VALUE_CHARS,
    HybridDecryptionError,
    decrypt_hybrid_password,
    is_hybrid_ciphertext,
)
from apps.authn.services.security.hybrid.kem_manager import get_or_create_auth_kem_keypair
from apps.authn.services.security.rsa.rsa_manager import AUTH_KEY_NAME, KEY_DECRYPTION_GRACE_PERIOD

from .helpers import seal, seal_raw


class HybridDecryptionTests(TestCase):
    def setUp(self):
        HybridKEMKeypair.objects.all().delete()
        self.keypair = get_or_create_auth_kem_keypair()
        self.key_id = str(self.keypair.key_id)

    def test_round_trip(self):
        for password in ("Correct-Horse-1", "pässwörd-\U0001f510", "x" * 512, ""):
            with self.subTest(password=password[:10]):
                self.assertEqual(decrypt_hybrid_password(seal(self.keypair, password), self.key_id), password)

    def test_ciphertext_size(self):
        self.assertEqual(len(seal_raw(self.keypair, "a" * 20)), 1120 + 20 + 16)

    def test_each_seal_is_different(self):
        self.assertNotEqual(seal(self.keypair, "same"), seal(self.keypair, "same"))

    def test_error_is_an_rsa_decryption_error_for_existing_callers(self):
        self.assertTrue(issubclass(HybridDecryptionError, RSADecryptionError))

    def test_is_hybrid_ciphertext(self):
        self.assertTrue(is_hybrid_ciphertext(seal(self.keypair, "x")))
        self.assertFalse(is_hybrid_ciphertext(base64.b64encode(b"r" * 256).decode()))
        self.assertFalse(is_hybrid_ciphertext(""))

    def test_ciphertext_bound_to_another_key_id_is_rejected(self):
        other = str(uuid.uuid4())
        with self.assertRaises(HybridDecryptionError):
            decrypt_hybrid_password(seal(self.keypair, "pw", key_id=other), self.key_id)

    def test_key_id_is_required_and_must_exist(self):
        value = seal(self.keypair, "pw")
        for key_id in (None, "", "not-a-uuid", str(uuid.uuid4())):
            with self.subTest(key_id=key_id), self.assertRaises(HybridDecryptionError):
                decrypt_hybrid_password(value, key_id)

    def test_retired_key_decrypts_within_grace_and_not_after(self):
        value = seal(self.keypair, "pw")
        self.keypair.rotate()
        self.assertEqual(decrypt_hybrid_password(value, self.key_id), "pw")
        HybridKEMKeypair.objects.filter(pk=self.keypair.pk).update(
            rotated_at=timezone.now() - KEY_DECRYPTION_GRACE_PERIOD - timedelta(seconds=1)
        )
        with self.assertRaisesMessage(HybridDecryptionError, "expired"):
            decrypt_hybrid_password(value, self.key_id)

    def test_key_with_another_algorithm_is_refused(self):
        value = seal(self.keypair, "pw")
        HybridKEMKeypair.objects.filter(pk=self.keypair.pk).update(algorithm="hpke-something-else")
        with self.assertRaisesMessage(HybridDecryptionError, "Unsupported"):
            decrypt_hybrid_password(value, self.key_id)

    def test_key_of_another_name_is_not_used(self):
        other = HybridKEMKeypair.objects.create(name="site-signing")
        with self.assertRaisesMessage(HybridDecryptionError, "Unknown"):
            decrypt_hybrid_password(seal(other, "pw"), str(other.key_id))

    def test_malformed_values_are_rejected(self):
        sealed = bytearray(seal_raw(self.keypair, "pw"))
        tampered_ct, tampered_enc = bytearray(sealed), bytearray(sealed)
        tampered_ct[-1] ^= 1
        tampered_enc[0] ^= 1
        cases = {
            "no prefix": base64.b64encode(bytes(sealed)).decode(),
            "empty body": HYBRID_PREFIX,
            "not base64": HYBRID_PREFIX + "!!!not-base64!!!",
            "too short": HYBRID_PREFIX + base64.b64encode(bytes(sealed[:1135])).decode(),
            "truncated tag": HYBRID_PREFIX + base64.b64encode(bytes(sealed[:-1])).decode(),
            "tampered ciphertext": HYBRID_PREFIX + base64.b64encode(bytes(tampered_ct)).decode(),
            "tampered encapsulation": HYBRID_PREFIX + base64.b64encode(bytes(tampered_enc)).decode(),
            "too long": HYBRID_PREFIX + "A" * MAX_HYBRID_VALUE_CHARS,
        }
        for name, value in cases.items():
            with self.subTest(name), self.assertRaises(HybridDecryptionError):
                decrypt_hybrid_password(value, self.key_id)

    def test_non_utf8_plaintext_is_rejected(self):
        from apps.authn.services.security.hybrid.decryption import hpke_info

        from .helpers import SUITE, public_key_of

        raw = SUITE.encrypt(b"\xff\xfe", public_key_of(self.keypair), info=hpke_info(self.key_id))
        with self.assertRaises(HybridDecryptionError):
            decrypt_hybrid_password(HYBRID_PREFIX + base64.b64encode(raw).decode(), self.key_id)

    def test_corrupt_stored_private_key_fails_closed(self):
        value = seal(self.keypair, "pw")
        HybridKEMKeypair.objects.filter(pk=self.keypair.pk).update(private_key="aes256gcm:AAAA")
        with self.assertRaises(HybridDecryptionError):
            decrypt_hybrid_password(value, self.key_id)

    def test_wrong_length_stored_private_key_fails_closed(self):
        from apps.authn.services.security.rsa.key_encryption import encrypt_pem

        value = seal(self.keypair, "pw")
        HybridKEMKeypair.objects.filter(pk=self.keypair.pk).update(
            private_key=encrypt_pem(base64.b64encode(b"\x00" * 95).decode())
        )
        with self.assertRaisesMessage(HybridDecryptionError, "wrong length"):
            decrypt_hybrid_password(value, self.key_id)

    def test_name_constant(self):
        self.assertEqual(self.keypair.name, AUTH_KEY_NAME)
