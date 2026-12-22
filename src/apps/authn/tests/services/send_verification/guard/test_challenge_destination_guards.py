"""Challenge issuance refuses anonymous callers, other members' contacts and missing destinations without a row."""

import uuid

from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.authn.models import ContactEmail, ContactPhone, Member, SendVerificationChallenge
from apps.authn.services.send_verification.guard.destinations import resolve_operation_destination
from apps.authn.services.send_verification.rules.constants import (
    AUTHENTICATED_OPERATIONS,
    OP_ADMIN_LOGIN_REMEMBERED_CODE,
    OP_ADMIN_LOGIN_REQUEST_CODE,
    OP_ADMIN_LOGIN_RESEND,
    OP_CONTACT_EMAIL_REQUEST_VERIFICATION,
    OP_CONTACT_PHONE_REQUEST_VERIFICATION,
    OP_PHONE_AUTH_REQUEST_CODE,
)
from apps.authn.tests.helpers.send_verification import CHALLENGE_PATH

ADMIN_CHALLENGE_PATH = "/admin/send-verification/challenge/"


@override_settings(SEND_VERIFICATION_TEST_AUTOSOLVE=False, SEND_VERIFICATION_MODE="enforce")
class ChallengeDestinationGuardTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.member = Member.objects.create_user(password="StrongPass123!", is_active=True)
        self.other = Member.objects.create_user(password="StrongPass123!", is_active=True)
        self.foreign_email = ContactEmail.objects.create(
            member=self.other, email_address="foreign@example.com", email_type="secondary"
        )
        self.foreign_phone = ContactPhone.objects.create(member=self.other, phone_number="2025550188")

    def authenticate(self):
        token = RefreshToken.for_user(self.member).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def challenge(self, data, path=CHALLENGE_PATH):
        return self.client.post(path, data, format="json")

    def assert_refused(self, response, status_code):
        self.assertEqual(response.status_code, status_code, response.data)
        self.assertFalse(SendVerificationChallenge.objects.exists())

    def test_every_authenticated_operation_needs_a_member(self):
        for operation in sorted(AUTHENTICATED_OPERATIONS):
            with self.subTest(operation=operation):
                response = self.challenge({"operation": operation, "contact_id": str(self.foreign_email.pk)})
                self.assert_refused(response, 401)

    def test_resolver_itself_refuses_anonymous_callers(self):
        request = RequestFactory().post(CHALLENGE_PATH)
        request.user = AnonymousUser()
        for operation in sorted(AUTHENTICATED_OPERATIONS):
            with self.subTest(operation=operation), self.assertRaises(PermissionDenied):
                resolve_operation_destination(request, operation=operation, data={})

    def test_another_members_contact_email_cannot_be_targeted(self):
        self.authenticate()
        response = self.challenge(
            {"operation": OP_CONTACT_EMAIL_REQUEST_VERIFICATION, "contact_id": str(self.foreign_email.pk)}
        )

        self.assert_refused(response, 400)
        self.assertEqual(response.data["code"], "verification_invalid")
        self.assertNotIn("foreign@example.com", str(response.data))

    def test_another_members_contact_phone_cannot_be_targeted(self):
        self.authenticate()
        response = self.challenge(
            {"operation": OP_CONTACT_PHONE_REQUEST_VERIFICATION, "id": str(self.foreign_phone.pk)}
        )

        self.assert_refused(response, 400)
        self.assertEqual(response.data["code"], "verification_invalid")

    def test_contact_operations_need_a_well_formed_contact_id(self):
        self.authenticate()
        for operation in (OP_CONTACT_EMAIL_REQUEST_VERIFICATION, OP_CONTACT_PHONE_REQUEST_VERIFICATION):
            for contact_id in (None, "not-a-uuid"):
                with self.subTest(operation=operation, contact_id=contact_id):
                    response = self.challenge({"operation": operation, "contact_id": contact_id})
                    self.assert_refused(response, 400)
                    self.assertEqual(response.data, {"contact_id": "A contact id is required."})

    def test_unknown_contact_id_is_invalid(self):
        self.authenticate()
        response = self.challenge({"operation": OP_CONTACT_EMAIL_REQUEST_VERIFICATION, "contact_id": str(uuid.uuid4())})

        self.assert_refused(response, 400)

    def test_phone_sign_in_needs_a_phone_number(self):
        response = self.challenge({"operation": OP_PHONE_AUTH_REQUEST_CODE, "region": "1-US"})

        self.assert_refused(response, 400)
        self.assertEqual(response.data, {"destination": "A phone number is required."})

    def test_phone_sign_in_challenge_is_bound_to_the_e164_number(self):
        response = self.challenge({"operation": OP_PHONE_AUTH_REQUEST_CODE, "phone": "(202) 555-0123"})

        self.assertEqual(response.status_code, 200, response.data)
        row = SendVerificationChallenge.objects.get(pk=response.data["challenge_id"])
        self.assertEqual((row.destination_kind, row.destination_normalized), ("phone", "+12025550123"))


@override_settings(SEND_VERIFICATION_TEST_AUTOSOLVE=False, SEND_VERIFICATION_MODE="enforce")
class AdminChallengeDestinationGuardTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def test_admin_request_code_needs_an_email(self):
        response = self.client.post(ADMIN_CHALLENGE_PATH, {"operation": OP_ADMIN_LOGIN_REQUEST_CODE}, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data, {"destination": "An email is required."})
        self.assertFalse(SendVerificationChallenge.objects.exists())

    def test_admin_resend_without_login_state_or_email_is_refused(self):
        response = self.client.post(ADMIN_CHALLENGE_PATH, {"operation": OP_ADMIN_LOGIN_RESEND}, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data, {"destination": "An email is required."})
        self.assertFalse(SendVerificationChallenge.objects.exists())

    def test_admin_remembered_code_without_a_remembered_member_is_refused(self):
        response = self.client.post(
            ADMIN_CHALLENGE_PATH,
            {"operation": OP_ADMIN_LOGIN_REMEMBERED_CODE, "email": "someone@example.com"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data, {"detail": "Unable to send verification code."})
        self.assertFalse(SendVerificationChallenge.objects.exists())
