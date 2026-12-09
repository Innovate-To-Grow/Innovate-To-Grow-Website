"""At-rest encryption of password-transport private keys: AES-256-GCM writes, Fernet dual read, tamper detection."""

import base64

from django.test import SimpleTestCase, override_settings

from apps.authn.services.security.rsa.key_encryption import decrypt_pem, encrypt_pem, is_encrypted, stored_algorithm

TEST_SECRET = "pqc-test-secret-key-not-a-real-secret"
# A stand-in for a PEM private key (no key material); assembled so secret scanners do not flag the literal.
_LABEL = " ".join(("PRIVATE", "KEY"))
PEM = f"-----BEGIN {_LABEL}-----\nTEST\n-----END {_LABEL}-----\n"
# Made by the previous release's Fernet code (key = SHA-256(TEST_SECRET)); proves rows stored before the upgrade read.
LEGACY_FERNET_VALUE = (
    "fernet:gAAAAABrGQ20MVCEpX7e4i9KFi1ouBHu6Mzph_960F3SxvNgTSqblO6g30UDtg-CYn53IsPofd5e282TO9_PoS4tmLXAPVTElnNdR0wm"
    "TdQ0pisS618NVb8owBdySNNh7QhLGd318yfj_sw6JzuCUESMELUY_6WABA=="
)


@override_settings(SECRET_KEY=TEST_SECRET)
class AtRestFormatTests(SimpleTestCase):
    def test_default_write_is_aes256gcm(self):
        stored = encrypt_pem(PEM)
        self.assertTrue(stored.startswith("aes256gcm:"))
        self.assertEqual(stored_algorithm(stored), "aes256gcm")
        self.assertEqual(decrypt_pem(stored), PEM)
        self.assertNotIn("TEST", stored)

    def test_layout_is_nonce_ciphertext_and_tag(self):
        raw = base64.urlsafe_b64decode(encrypt_pem(PEM)[len("aes256gcm:") :])
        self.assertEqual(len(raw), 12 + len(PEM.encode()) + 16)

    def test_each_write_uses_a_fresh_nonce(self):
        self.assertNotEqual(encrypt_pem(PEM), encrypt_pem(PEM))

    @override_settings(AUTH_KEY_AT_REST_ALGORITHM="fernet")
    def test_rollback_setting_writes_fernet(self):
        stored = encrypt_pem(PEM)
        self.assertEqual(stored_algorithm(stored), "fernet")
        self.assertEqual(decrypt_pem(stored), PEM)

    def test_explicit_algorithm_overrides_setting(self):
        self.assertEqual(stored_algorithm(encrypt_pem(PEM, algorithm="fernet")), "fernet")

    def test_legacy_fernet_value_from_previous_release_still_decrypts(self):
        self.assertTrue(is_encrypted(LEGACY_FERNET_VALUE))
        self.assertEqual(decrypt_pem(LEGACY_FERNET_VALUE), PEM)

    def test_plaintext_is_returned_unchanged(self):
        self.assertEqual(decrypt_pem(PEM), PEM)
        self.assertFalse(is_encrypted(PEM))
        self.assertIsNone(stored_algorithm(PEM))

    def test_unknown_algorithm_is_refused(self):
        with self.assertRaises(ValueError):
            encrypt_pem(PEM, algorithm="aes128")
        with override_settings(AUTH_KEY_AT_REST_ALGORITHM="rot13"), self.assertRaises(ValueError):
            encrypt_pem(PEM)

    def test_tampered_ciphertext_is_rejected(self):
        stored = encrypt_pem(PEM)
        raw = bytearray(base64.urlsafe_b64decode(stored[len("aes256gcm:") :]))
        raw[20] ^= 0x01
        with self.assertRaisesMessage(ValueError, "Failed to decrypt private key"):
            decrypt_pem("aes256gcm:" + base64.urlsafe_b64encode(bytes(raw)).decode())

    def test_truncated_and_garbage_values_are_rejected(self):
        for value in ("aes256gcm:", "aes256gcm:AAAA", "aes256gcm:not base64!!", "fernet:garbage"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                decrypt_pem(value)

    def test_prefix_is_authenticated(self):
        # The same bytes under another label must not decrypt: the prefix is the AEAD associated data.
        body = encrypt_pem(PEM)[len("aes256gcm:") :]
        with self.assertRaises(ValueError):
            decrypt_pem("fernet:" + body)

    def test_other_secret_key_cannot_decrypt(self):
        stored = encrypt_pem(PEM)
        fernet_stored = encrypt_pem(PEM, algorithm="fernet")
        with override_settings(SECRET_KEY="a-different-secret-key"):
            for value in (stored, fernet_stored):
                with self.subTest(value=value[:10]), self.assertRaisesMessage(ValueError, "SECRET_KEY changed"):
                    decrypt_pem(value)
