"""A password chosen at /register/ applies only for the caller that chose it (pre-account-takeover regression).

Anyone can call /register/ for any address. Before the fix the chosen password went straight onto the pending
member, so it survived when the real owner later proved the address through any other path (the passwordless
email-code flow, or the link the squatter's /register/ emailed them) and the squatter could then sign in.
"""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient, APITestCase

from apps.authn.models import ContactEmail, EmailAuthChallenge

Member = get_user_model()
CODE = "654321"
OWNER = "owner@example.org"
OWNER_PASSWORD = "Owner-Chosen-Pass-123!"
SQUATTER_PASSWORD = "Squatter-Chosen-Pass-987!"


@patch("apps.authn.services.email.send_email.send_verification_email")
@patch("apps.authn.services.email.challenges._random_code", return_value=CODE)
class RegisterPasswordBindingTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.owner = APIClient()
        self.squatter = APIClient()

    def _register(self, client, password):
        response = client.post(
            "/authn/register/",
            {
                "email": OWNER,
                "password": password,
                "password_confirm": password,
                "first_name": "Ada",
                "last_name": "Example",
                "organization": "Example Org",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 202, response.data)
        # A later code for the same address is not held back by the resend cooldown.
        EmailAuthChallenge.objects.filter(target_email=OWNER).update(last_sent_at=None)
        return response.data.get("registration_token")

    def _verify(self, client, token=None):
        payload = {"email": OWNER, "code": CODE, **({"registration_token": token} if token else {})}
        return client.post("/authn/register/verify-code/", payload, format="json")

    def _login(self, client, password):
        return client.post("/authn/login/", {"email": OWNER, "password": password}, format="json")

    def _member(self):
        return ContactEmail.objects.get(email_address=OWNER).member

    def test_owner_with_token_gets_the_chosen_password(self, _code, _send):
        token = self._register(self.owner, OWNER_PASSWORD)
        self.assertTrue(token)
        self.assertFalse(self._member().has_usable_password())

        self.assertEqual(self._verify(self.owner, token).status_code, 200)

        self.assertEqual(self._login(self.owner, OWNER_PASSWORD).status_code, 200)
        self.assertFalse(
            EmailAuthChallenge.objects.filter(member=self._member()).exclude(pending_password="").exists(),
            "the stored password hash is dropped once the registration completes",
        )

    def test_resent_code_still_applies_the_password_for_the_same_caller(self, _code, _send):
        token = self._register(self.owner, OWNER_PASSWORD)
        resend = self.owner.post("/authn/register/resend-code/", {"email": OWNER}, format="json")
        self.assertEqual(resend.status_code, 202, resend.data)

        self.assertEqual(self._verify(self.owner, token).status_code, 200)

        self.assertEqual(self._login(self.owner, OWNER_PASSWORD).status_code, 200)

    def test_passwordless_signup_discards_a_squatted_password(self, _code, _send):
        self._register(self.squatter, SQUATTER_PASSWORD)

        request = self.owner.post("/authn/email-auth/request-code/", {"email": OWNER, "source": "login"}, format="json")
        self.assertEqual(request.status_code, 202, request.data)
        verify = self.owner.post("/authn/email-auth/verify-code/", {"email": OWNER, "code": CODE}, format="json")
        self.assertEqual(verify.status_code, 200, verify.data)

        member = self._member()
        self.assertTrue(member.is_active)
        self.assertFalse(member.has_usable_password())
        self.assertNotEqual(self._login(self.squatter, SQUATTER_PASSWORD).status_code, 200)

    def test_owner_following_the_squatters_email_does_not_adopt_its_password(self, _code, _send):
        self._register(self.squatter, SQUATTER_PASSWORD)

        # The owner opens the link the squatter's /register/ emailed them: same code, but not the squatter's token.
        self.assertEqual(self._verify(self.owner).status_code, 200)

        self.assertFalse(self._member().has_usable_password())
        self.assertNotEqual(self._login(self.squatter, SQUATTER_PASSWORD).status_code, 200)

    def test_a_later_register_by_someone_else_cannot_choose_the_password(self, _code, _send):
        owner_token = self._register(self.owner, OWNER_PASSWORD)
        self._register(self.squatter, SQUATTER_PASSWORD)

        # The owner enters the newest code (the squatter's /register/ sent it to the owner's inbox).
        self.assertEqual(self._verify(self.owner, owner_token).status_code, 200)

        self.assertFalse(self._member().has_usable_password())
        self.assertNotEqual(self._login(self.squatter, SQUATTER_PASSWORD).status_code, 200)

    def test_wrong_token_does_not_apply_the_password(self, _code, _send):
        self._register(self.owner, OWNER_PASSWORD)

        self.assertEqual(self._verify(self.owner, "not-the-token").status_code, 200)

        self.assertFalse(self._member().has_usable_password())

    def test_password_on_a_pending_member_from_before_the_fix_is_dropped(self, _code, _send):
        legacy = Member.objects.create_user(
            password=SQUATTER_PASSWORD, is_active=False, registration_pending=True, first_name="Old"
        )
        ContactEmail.objects.create(member=legacy, email_address=OWNER, email_type="primary", verified=False)

        request = self.owner.post("/authn/email-auth/request-code/", {"email": OWNER, "source": "login"}, format="json")
        self.assertEqual(request.status_code, 202, request.data)
        self.assertEqual(self._verify(self.owner).status_code, 200)

        legacy.refresh_from_db()
        self.assertTrue(legacy.is_active)
        self.assertFalse(legacy.has_usable_password())
