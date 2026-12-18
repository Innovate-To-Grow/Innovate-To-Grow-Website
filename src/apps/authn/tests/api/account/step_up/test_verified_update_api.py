"""PATCH /authn/profile/verified-update/: allowlisted edits behind a grant, with optimistic concurrency."""

from datetime import timedelta
from unittest.mock import patch

from django.contrib.admin.models import LogEntry
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.authn.models import AccountStepUpGrant, ContactEmail, Member
from apps.authn.services import revoke_member_sessions
from apps.authn.tests.helpers import bearer_header, create_test_member

UPDATE = "/authn/profile/verified-update/"
CODE = "975310"
CURRENT = {"first_name": "Ada", "middle_name": "", "last_name": "Lovelace", "organization": "", "title": ""}


class VerifiedUpdateApiTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.member = create_test_member("ada@example.com", first_name="Ada", last_name="Lovelace")
        self.legacy = RefreshToken.for_user(self.member)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.legacy.access_token}")
        self.grant = self.step_up(self.client, self.member)

    @staticmethod
    def step_up(client, member) -> str:
        contact = ContactEmail.objects.get(member=member, email_type="primary")
        with (
            patch("apps.authn.services.email.challenges._random_code", return_value=CODE),
            patch("apps.authn.services.email.send_email.send_verification_email"),
        ):
            body = {"contact_kind": "email", "contact_id": str(contact.pk)}
            sent = client.post("/authn/profile/step-up/request-code/", body, format="json")
            verified = client.post(
                "/authn/profile/step-up/verify-code/",
                {**body, "challenge_id": sent.data["challenge_id"], "code": CODE},
                format="json",
            )
        return verified.data["grant"]

    def patch_profile(self, changes, expected=None, grant=None, client=None):
        body = {"grant": self.grant if grant is None else grant, "changes": changes}
        body["expected"] = CURRENT if expected is None else expected
        return (client or self.client).patch(UPDATE, body, format="json")

    def test_update_is_saved_on_the_account_and_read_back_fresh(self):
        response = self.patch_profile({"organization": "Analytical Engines", "title": "Analyst"})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual((response.data["organization"], response.data["title"]), ("Analytical Engines", "Analyst"))
        self.assertNotIn(self.grant, str(response.data))

        fresh = self.client.get("/authn/profile/")
        self.assertEqual((fresh.data["organization"], fresh.data["title"]), ("Analytical Engines", "Analyst"))
        self.assertTrue(LogEntry.objects.filter(object_id=str(self.member.pk)).exists())

    def test_legacy_tokens_are_scoped_to_one_access_token_until_the_first_refresh(self):
        other = APIClient()
        other.credentials(HTTP_AUTHORIZATION=bearer_header(self.member))
        response = self.patch_profile({"title": "Analyst"}, client=other)
        self.assertEqual((response.status_code, response.data["code"]), (403, "step_up_required"))
        rotated = other.post("/authn/refresh/", {"refresh": str(self.legacy)}, format="json")
        self.assertEqual(rotated.status_code, 200, rotated.data)
        replacement = AccessToken(rotated.data["access"])
        self.assertEqual(replacement["sid"], RefreshToken(rotated.data["refresh"])["sid"])
        other.credentials(HTTP_AUTHORIZATION=f"Bearer {replacement}")
        self.assertEqual(self.patch_profile({"title": "Analyst"}, client=other).status_code, 403)
        self.assertEqual(self.patch_profile({"title": "Analyst"}).status_code, 200)

    def test_a_missing_session_cannot_be_replaced_with_a_request_body_field(self):
        token = self.legacy.access_token
        token["sid"] = ""
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        body = {"grant": self.grant, "changes": {"title": "Analyst"}, "expected": CURRENT, "sid": "forged"}
        self.assertEqual(self.client.patch(UPDATE, body, format="json").status_code, 401)

    def test_a_grant_follows_token_rotation_but_cannot_be_shared_between_logins(self):
        credentials = {"email": "ada@example.com", "password": "testpass123"}
        first = self.client.post("/authn/login/", credentials, format="json")
        self.assertEqual(first.status_code, 200, first.data)
        access = AccessToken(first.data["access"])
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        grant = self.step_up(self.client, self.member)

        other = APIClient()
        second = other.post("/authn/login/", credentials, format="json")
        self.assertEqual(second.status_code, 200, second.data)
        self.assertNotEqual(AccessToken(second.data["access"])["sid"], access["sid"])
        other.credentials(HTTP_AUTHORIZATION=f"Bearer {second.data['access']}")
        body = {"grant": grant, "changes": {"title": "Analyst"}, "expected": CURRENT, "sid": access["sid"]}
        refused = other.patch(UPDATE, body, format="json")
        self.assertEqual((refused.status_code, refused.data["code"]), (403, "step_up_required"))
        self.member.refresh_from_db()
        self.assertFalse(self.member.title)

        rotated = self.client.post("/authn/refresh/", {"refresh": first.data["refresh"]}, format="json")
        self.assertEqual(rotated.status_code, 200, rotated.data)
        replacement = AccessToken(rotated.data["access"])
        self.assertNotEqual(replacement["jti"], access["jti"])
        self.assertEqual(replacement["sid"], access["sid"])
        self.assertEqual(RefreshToken(rotated.data["refresh"])["sid"], access["sid"])
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {replacement}")
        self.assertEqual(self.patch_profile({"title": "Analyst"}, grant=grant).status_code, 200)

    def test_missing_wrong_expired_revoked_or_foreign_grants_are_403(self):
        other = create_test_member("other@example.com")
        other_client = APIClient()
        other_client.credentials(HTTP_AUTHORIZATION=bearer_header(other))
        foreign_grant = self.step_up(other_client, other)
        for grant in ("", "nope", foreign_grant):
            with self.subTest(grant=grant):
                response = self.patch_profile({"title": "Analyst"}, grant=grant)
                self.assertEqual(response.status_code, 403)
                self.assertEqual(response.data["code"], "step_up_required")

        AccountStepUpGrant.objects.filter(member=self.member).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.patch_profile({"title": "Analyst"}).status_code, 403)
        fresh_grant = self.step_up(self.client, self.member)
        revoke_member_sessions(self.member)
        self.assertEqual(self.patch_profile({"title": "Analyst"}, grant=fresh_grant).status_code, 403)
        self.assertFalse(Member.objects.get(pk=self.member.pk).title)

    def test_non_allowlisted_fields_are_400_and_change_nothing(self):
        for changes in ({"email": "evil@example.com"}, {"is_staff": True}, {"email_subscribe": False}):
            with self.subTest(changes=changes):
                response = self.patch_profile(changes)
                self.assertEqual(response.status_code, 400, response.data)
                self.assertIn("changes", response.data)
        fresh = Member.objects.get(pk=self.member.pk)
        self.assertFalse(fresh.is_staff)
        self.assertEqual(ContactEmail.objects.get(member=self.member).email_address, "ada@example.com")
        self.assertTrue(ContactEmail.objects.get(member=self.member).subscribe)

    def test_invalid_values_are_field_errors(self):
        response = self.patch_profile({"first_name": "", "title": "x" * 256})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.data), {"first_name", "title"})

    def test_a_concurrent_change_is_a_409_with_the_current_values(self):
        Member.objects.filter(pk=self.member.pk).update(first_name="Augusta")
        response = self.patch_profile({"first_name": "Ada Augusta"})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "profile_conflict")
        self.assertEqual(response.data["current"], {**CURRENT, "first_name": "Augusta"})
        self.assertEqual(Member.objects.get(pk=self.member.pk).first_name, "Augusta")

    def test_signed_out_callers_are_401(self):
        response = APIClient().patch(UPDATE, {"grant": self.grant, "changes": {"title": "x"}}, format="json")
        self.assertEqual(response.status_code, 401)
