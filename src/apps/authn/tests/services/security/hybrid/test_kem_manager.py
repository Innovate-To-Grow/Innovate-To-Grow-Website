"""Hybrid key pairs: generation, at-rest storage, rotation on the RSA schedule, purge, admin."""

import base64
from datetime import timedelta

from django.contrib.admin.sites import AdminSite
from django.db import IntegrityError
from django.test import RequestFactory, TestCase
from django.utils import timezone

from apps.authn.admin import HybridKEMKeypairAdmin
from apps.authn.models import HybridKEMKeypair, Member
from apps.authn.models.security.hybrid_kem_keypair import HYBRID_ALGORITHM
from apps.authn.services.security.hybrid.kem_manager import (
    get_kem_public_key,
    get_or_create_auth_kem_keypair,
    purge_retired_auth_kem_keypairs,
)
from apps.authn.services.security.rsa.key_encryption import stored_algorithm
from apps.authn.services.security.rsa.rsa_manager import AUTH_KEY_NAME, KEY_PURGE_RETENTION, KEY_ROTATION_INTERVAL


class HybridKeypairModelTests(TestCase):
    def setUp(self):
        HybridKEMKeypair.objects.all().delete()

    def test_generated_key_sizes(self):
        public_b64, private_b64 = HybridKEMKeypair.generate_keypair()
        self.assertEqual(len(base64.b64decode(public_b64)), 1184 + 32)
        self.assertEqual(len(base64.b64decode(private_b64)), 64 + 32)

    def test_save_generates_keys_and_encrypts_private_half_at_rest(self):
        keypair = HybridKEMKeypair.objects.create(name=AUTH_KEY_NAME)
        stored = HybridKEMKeypair.objects.get(pk=keypair.pk)
        self.assertEqual(stored.algorithm, HYBRID_ALGORITHM)
        self.assertEqual(stored_algorithm(stored.private_key), "aes256gcm")
        self.assertEqual(len(base64.b64decode(stored.decrypted_private_key)), 96)

    def test_each_key_is_unique(self):
        first = HybridKEMKeypair.objects.create(name="a")
        second = HybridKEMKeypair.objects.create(name="b")
        self.assertNotEqual(first.public_key, second.public_key)
        self.assertNotEqual(first.key_id, second.key_id)

    def test_only_one_active_key_per_name(self):
        HybridKEMKeypair.objects.create(name=AUTH_KEY_NAME, is_active=True)
        with self.assertRaises(IntegrityError):
            HybridKEMKeypair.objects.create(name=AUTH_KEY_NAME, is_active=True)

    def test_rotate_retires_and_replaces_without_touching_old_material(self):
        keypair = HybridKEMKeypair.objects.create(name=AUTH_KEY_NAME)
        old_public = keypair.public_key
        replacement = keypair.rotate()
        retired = HybridKEMKeypair.objects.get(pk=keypair.pk)
        self.assertFalse(retired.is_active)
        self.assertIsNotNone(retired.rotated_at)
        self.assertEqual(retired.public_key, old_public)
        self.assertTrue(replacement.is_active)
        self.assertNotEqual(replacement.key_id, keypair.key_id)

    def test_rotating_a_retired_key_is_refused(self):
        keypair = HybridKEMKeypair.objects.create(name=AUTH_KEY_NAME)
        keypair.rotate()
        with self.assertRaises(ValueError):
            HybridKEMKeypair.objects.get(pk=keypair.pk).rotate()

    def test_deactivate(self):
        keypair = HybridKEMKeypair.objects.create(name=AUTH_KEY_NAME)
        keypair.deactivate()
        self.assertFalse(HybridKEMKeypair.objects.get(pk=keypair.pk).is_active)
        self.assertEqual(str(keypair), f"{AUTH_KEY_NAME} ({keypair.key_id})")


class HybridKeyManagerTests(TestCase):
    def setUp(self):
        HybridKEMKeypair.objects.all().delete()

    def test_first_call_creates_then_reuses(self):
        first = get_or_create_auth_kem_keypair()
        self.assertEqual(get_or_create_auth_kem_keypair().pk, first.pk)
        algorithm, public_key, key_id = get_kem_public_key()
        self.assertEqual((algorithm, public_key, key_id), (HYBRID_ALGORITHM, first.public_key, str(first.key_id)))

    def test_rotates_after_the_rsa_rotation_interval(self):
        first = get_or_create_auth_kem_keypair()
        HybridKEMKeypair.objects.filter(pk=first.pk).update(
            created_at=timezone.now() - KEY_ROTATION_INTERVAL - timedelta(minutes=1)
        )
        second = get_or_create_auth_kem_keypair()
        self.assertNotEqual(second.pk, first.pk)
        self.assertFalse(HybridKEMKeypair.objects.get(pk=first.pk).is_active)

    def test_purge_deletes_only_keys_retired_past_retention(self):
        old = HybridKEMKeypair.objects.create(name=AUTH_KEY_NAME, is_active=False)
        recent = HybridKEMKeypair.objects.create(name=AUTH_KEY_NAME, is_active=False)
        never_rotated = HybridKEMKeypair.objects.create(name=AUTH_KEY_NAME, is_active=False)
        active = HybridKEMKeypair.objects.create(name=AUTH_KEY_NAME, is_active=True)
        now = timezone.now()
        HybridKEMKeypair.objects.filter(pk=old.pk).update(rotated_at=now - KEY_PURGE_RETENTION - timedelta(seconds=1))
        HybridKEMKeypair.objects.filter(pk=recent.pk).update(rotated_at=now - timedelta(hours=1))
        HybridKEMKeypair.objects.filter(pk=never_rotated.pk).update(
            rotated_at=None, updated_at=now - KEY_PURGE_RETENTION - timedelta(seconds=1)
        )
        self.assertEqual(purge_retired_auth_kem_keypairs(), 2)
        self.assertEqual(set(HybridKEMKeypair.objects.values_list("pk", flat=True)), {recent.pk, active.pk})


class HybridKeypairAdminTests(TestCase):
    def setUp(self):
        HybridKEMKeypair.objects.all().delete()
        self.admin = HybridKEMKeypairAdmin(HybridKEMKeypair, AdminSite())
        self.staff = Member.objects.create_user(email="admin@example.com", password="x", is_active=True)
        self.staff.is_staff = self.staff.is_superuser = True
        self.staff.save()
        self.keypair = HybridKEMKeypair.objects.create(name=AUTH_KEY_NAME)

    def _request(self, method="get"):
        request = getattr(RequestFactory(), method)("/admin/")
        request.user = self.staff
        request._messages = type("M", (), {"add": lambda *a, **k: None})()
        return request

    def test_private_key_is_never_shown_and_nothing_is_editable(self):
        self.assertNotIn("private_key", self.admin.fields)
        self.assertEqual(self.admin.readonly_fields, self.admin.fields)
        self.assertFalse(self.admin.has_add_permission(self._request()))
        self.assertFalse(self.admin.has_change_permission(self._request("post"), self.keypair))

    def test_rotate_and_deactivate_actions(self):
        queryset = HybridKEMKeypair.objects.filter(pk=self.keypair.pk)
        self.admin.rotate_keypairs(self._request("post"), queryset)
        self.assertEqual(HybridKEMKeypair.objects.filter(is_active=True).count(), 1)
        replacement = HybridKEMKeypair.objects.get(is_active=True)
        self.assertNotEqual(replacement.pk, self.keypair.pk)
        self.admin.deactivate_keypairs(self._request("post"), HybridKEMKeypair.objects.all())
        self.assertFalse(HybridKEMKeypair.objects.filter(is_active=True).exists())


class HybridKeyReencryptionTests(TestCase):
    def test_hybrid_rows_are_rewritten_with_identical_key_material(self):
        from apps.authn.services.security.rsa.key_encryption import encrypt_pem
        from apps.authn.services.security.rsa.key_reencryption import reencrypt_private_keys

        HybridKEMKeypair.objects.all().delete()
        public_b64, private_b64 = HybridKEMKeypair.generate_keypair()
        keypair = HybridKEMKeypair.objects.create(
            name=AUTH_KEY_NAME, public_key=public_b64, private_key=encrypt_pem(private_b64, algorithm="fernet")
        )
        result = reencrypt_private_keys("aes256gcm")
        stored = HybridKEMKeypair.objects.get(pk=keypair.pk)
        self.assertEqual(result.rewritten["authn.HybridKEMKeypair"], 1)
        self.assertEqual(stored_algorithm(stored.private_key), "aes256gcm")
        self.assertEqual(stored.decrypted_private_key, private_b64)
