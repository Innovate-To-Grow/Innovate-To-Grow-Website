"""Re-encrypting stored private keys between at-rest formats, and RSA sign-in surviving it."""

import base64
from io import StringIO

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from apps.authn.models import RSAKeypair
from apps.authn.services.security.rsa.decryption import decrypt_password
from apps.authn.services.security.rsa.key_encryption import encrypt_pem, stored_algorithm
from apps.authn.services.security.rsa.key_reencryption import reencrypt_private_keys
from apps.authn.services.security.rsa.rsa_manager import AUTH_KEY_NAME, clear_private_key_cache


def _encrypt_for(keypair: RSAKeypair, password: str) -> str:
    public_key = serialization.load_pem_public_key(keypair.public_key_pem.encode())
    oaep = padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None)
    return base64.b64encode(public_key.encrypt(password.encode(), oaep)).decode()


class ReencryptPrivateKeysTests(TestCase):
    def setUp(self):
        RSAKeypair.objects.all().delete()
        clear_private_key_cache()

    def _legacy_fernet_key(self, *, active=True) -> RSAKeypair:
        public_pem, private_pem = RSAKeypair.generate_keypair()
        return RSAKeypair.objects.create(
            name=AUTH_KEY_NAME,
            public_key_pem=public_pem,
            private_key_pem=encrypt_pem(private_pem, algorithm="fernet"),
            is_active=active,
        )

    def _format(self, keypair: RSAKeypair) -> str | None:
        return stored_algorithm(RSAKeypair.objects.get(pk=keypair.pk).private_key_pem)

    def test_new_keys_are_stored_as_aes256gcm(self):
        keypair = RSAKeypair.objects.create(name=AUTH_KEY_NAME, is_active=True)
        self.assertEqual(self._format(keypair), "aes256gcm")

    def test_fernet_rows_are_rewritten_and_still_decrypt_passwords(self):
        keypair = self._legacy_fernet_key()
        ciphertext = _encrypt_for(keypair, "Correct-Horse-1")
        self.assertEqual(decrypt_password(ciphertext, str(keypair.key_id)), "Correct-Horse-1")

        result = reencrypt_private_keys("aes256gcm")

        self.assertEqual(result.rewritten["authn.RSAKeypair"], 1)
        self.assertEqual(self._format(keypair), "aes256gcm")
        clear_private_key_cache()
        # A ciphertext made before the rewrite still decrypts: the key material and key id are unchanged.
        self.assertEqual(decrypt_password(ciphertext, str(keypair.key_id)), "Correct-Horse-1")

    def test_second_run_is_a_no_op(self):
        self._legacy_fernet_key()
        reencrypt_private_keys("aes256gcm")
        result = reencrypt_private_keys("aes256gcm")
        self.assertEqual(result.total_rewritten, 0)
        self.assertEqual(result.unchanged["authn.RSAKeypair"], 1)

    def test_dry_run_writes_nothing(self):
        keypair = self._legacy_fernet_key()
        result = reencrypt_private_keys("aes256gcm", dry_run=True)
        self.assertEqual(result.total_rewritten, 1)
        self.assertEqual(self._format(keypair), "fernet")

    def test_rollback_target_rewrites_back_to_fernet(self):
        keypair = RSAKeypair.objects.create(name=AUTH_KEY_NAME, is_active=True)
        ciphertext = _encrypt_for(keypair, "Correct-Horse-1")
        reencrypt_private_keys("fernet")
        self.assertEqual(self._format(keypair), "fernet")
        clear_private_key_cache()
        self.assertEqual(decrypt_password(ciphertext, str(keypair.key_id)), "Correct-Horse-1")

    def test_retired_keys_in_grace_are_rewritten_too(self):
        retired = self._legacy_fernet_key(active=False)
        reencrypt_private_keys("aes256gcm")
        self.assertEqual(self._format(retired), "aes256gcm")

    def test_unknown_target_is_refused_before_any_write(self):
        keypair = self._legacy_fernet_key()
        with self.assertRaises(ValueError):
            reencrypt_private_keys("aes128")
        self.assertEqual(self._format(keypair), "fernet")


class ReencryptCommandTests(TestCase):
    def setUp(self):
        RSAKeypair.objects.all().delete()
        public_pem, private_pem = RSAKeypair.generate_keypair()
        self.private_pem = private_pem
        self.keypair = RSAKeypair.objects.create(
            name=AUTH_KEY_NAME,
            public_key_pem=public_pem,
            private_key_pem=encrypt_pem(private_pem, algorithm="fernet"),
        )

    def test_command_defaults_to_setting_and_prints_counts_only(self):
        out = StringIO()
        call_command("reencrypt_auth_private_keys", stdout=out)
        text = out.getvalue()
        self.assertIn("authn.RSAKeypair: rewrote 1", text)
        self.assertIn("Target format: aes256gcm", text)
        self.assertNotIn("PRIVATE KEY", text)
        self.assertNotIn(self.private_pem.splitlines()[1], text)

    @override_settings(AUTH_KEY_AT_REST_ALGORITHM="fernet")
    def test_command_follows_rollback_setting(self):
        out = StringIO()
        call_command("reencrypt_auth_private_keys", stdout=out)
        self.assertIn("total rewrote: 0", out.getvalue())

    def test_command_dry_run_and_explicit_target(self):
        out = StringIO()
        call_command("reencrypt_auth_private_keys", "--dry-run", "--to", "aes256gcm", stdout=out)
        self.assertIn("would rewrite 1", out.getvalue())
        self.assertEqual(stored_algorithm(RSAKeypair.objects.get(pk=self.keypair.pk).private_key_pem), "fernet")

    def test_command_rejects_unknown_target(self):
        with self.assertRaises(CommandError):
            call_command("reencrypt_auth_private_keys", "--to", "aes128")
