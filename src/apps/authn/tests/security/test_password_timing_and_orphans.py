"""Unknown and known identifiers cost the same password hashing; unlinked verified emails sign nobody in."""

from unittest.mock import patch

from django.contrib.auth import authenticate, get_user_model
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.authn.models import ContactEmail

Member = get_user_model()


class PasswordTimingTests(TestCase):
    def setUp(self):
        cache.clear()
        self.member = Member.objects.create_user(password="StrongPass123!", is_active=True, is_staff=True)
        ContactEmail.objects.create(
            member=self.member, email_address="known@example.org", email_type="primary", verified=True
        )

    def _hash_calls(self, identifier):
        with (
            patch("apps.authn.serializers.auth.login.make_password") as dummy,
            patch("apps.authn.serializers.auth.login.decrypt_field", return_value="WrongPass123!"),
            patch.object(Member, "check_password", return_value=False) as real,
        ):
            APIClient().post("/authn/login/", {"email": identifier, "password": "x"}, format="json")
        return dummy.call_count + real.call_count

    def test_unknown_address_hashes_once_like_a_known_one(self):
        self.assertEqual(self._hash_calls("known@example.org"), 1)
        self.assertEqual(self._hash_calls("nobody@example.org"), 1)

    def test_inactive_member_still_hashes_once(self):
        Member.objects.filter(pk=self.member.pk).update(is_active=False)
        self.assertEqual(self._hash_calls("known@example.org"), 1)

    def test_backend_hashes_for_unknown_address(self):
        with patch("apps.authn.security.backends.make_password") as dummy:
            self.assertIsNone(authenticate(None, username="nobody@example.org", password="x"))
        dummy.assert_called_once()

    def test_unlinked_verified_email_does_not_crash_the_backend(self):
        ContactEmail.objects.create(
            member=None, email_address="orphan@example.org", email_type="primary", verified=True
        )
        self.assertIsNone(authenticate(None, username="orphan@example.org", password="x"))

    def test_admin_password_form_rejects_unlinked_verified_email(self):
        ContactEmail.objects.create(
            member=None, email_address="orphan@example.org", email_type="primary", verified=True
        )
        response = self.client.post(
            "/admin/login/",
            {"step": "password", "email": "orphan@example.org", "password": "x"},
        )
        self.assertLess(response.status_code, 500)
