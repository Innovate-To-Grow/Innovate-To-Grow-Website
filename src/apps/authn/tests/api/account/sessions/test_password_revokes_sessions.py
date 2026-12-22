"""A password reset or change ends the member's other refresh-token sessions (audit s18-01)."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.authn.models import ContactEmail

Member = get_user_model()
NEW_PASSWORD = "BrandNewPass123!"


@patch("apps.authn.services.email.send_email.send_verification_email")
@patch("apps.authn.services.email.challenges._random_code", return_value="654321")
class PasswordRevokesSessionsTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.member = Member.objects.create_user(password="StrongPass123!", is_active=True)
        ContactEmail.objects.create(
            member=self.member, email_address="member@example.com", email_type="primary", verified=True
        )
        self.stolen = str(RefreshToken.for_user(self.member))
        self.current = str(RefreshToken.for_user(self.member))

    def _refresh_status(self, token):
        return self.client.post("/authn/refresh/", {"refresh": token}, format="json").status_code

    def test_password_reset_revokes_every_refresh_token(self, _code, _send):
        self.client.post("/authn/password-reset/request-code/", {"email": "member@example.com"}, format="json")
        verified = self.client.post(
            "/authn/password-reset/verify-code/", {"email": "member@example.com", "code": "654321"}, format="json"
        )
        confirm = self.client.post(
            "/authn/password-reset/confirm/",
            {
                "email": "member@example.com",
                "verification_token": verified.data["verification_token"],
                "new_password": NEW_PASSWORD,
                "new_password_confirm": NEW_PASSWORD,
            },
            format="json",
        )
        self.assertEqual(confirm.status_code, 200)
        self.assertEqual(self._refresh_status(self.stolen), 401)
        self.assertEqual(self._refresh_status(self.current), 401)

    def _change_with_code(self, **extra):
        self.client.force_authenticate(user=self.member)
        self.client.post("/authn/change-password/request-code/", {"email": "member@example.com"}, format="json")
        verified = self.client.post(
            "/authn/change-password/verify-code/", {"email": "member@example.com", "code": "654321"}, format="json"
        )
        return self.client.post(
            "/authn/change-password/confirm/",
            {
                "verification_token": verified.data["verification_token"],
                "new_password": NEW_PASSWORD,
                "new_password_confirm": NEW_PASSWORD,
                **extra,
            },
            format="json",
        )

    def test_code_change_keeps_only_the_callers_own_session(self, _code, _send):
        self.assertEqual(self._change_with_code(refresh=self.current).status_code, 200)
        self.client.force_authenticate(user=None)
        self.assertEqual(self._refresh_status(self.stolen), 401)
        self.assertEqual(self._refresh_status(self.current), 200)

    def test_code_change_ignores_another_members_refresh_token(self, _code, _send):
        other = Member.objects.create_user(password="OtherPass123!", is_active=True)
        foreign = str(RefreshToken.for_user(other))
        self.assertEqual(self._change_with_code(refresh=foreign).status_code, 200)
        self.client.force_authenticate(user=None)
        self.assertEqual(self._refresh_status(self.current), 401)
        self.assertEqual(self._refresh_status(foreign), 200)

    def test_legacy_change_password_revokes_other_sessions(self, _code, _send):
        self.client.force_authenticate(user=self.member)
        with (
            patch("apps.authn.serializers.ChangePasswordSerializer.is_valid", return_value=True),
            patch(
                "apps.authn.serializers.ChangePasswordSerializer.validated_data",
                {"_decrypted_new_password": NEW_PASSWORD},
                create=True,
            ),
        ):
            resp = self.client.post("/authn/change-password/", {"refresh": self.current}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.client.force_authenticate(user=None)
        self.assertEqual(self._refresh_status(self.stolen), 401)
        self.assertEqual(self._refresh_status(self.current), 401)
        self.assertEqual(self._refresh_status(resp.data["refresh"]), 200)
