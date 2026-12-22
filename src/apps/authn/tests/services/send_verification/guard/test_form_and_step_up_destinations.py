"""Challenge destinations of the dynamic form and account step-up operations."""

import uuid

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.authn.models import ContactEmail, ContactPhone, SendVerificationChallenge
from apps.authn.services.send_verification import normalize_dynamic_form_destination
from apps.authn.services.send_verification.rules.constants import (
    AUTHENTICATED_OPERATIONS,
    OP_ACCOUNT_UPDATE_REQUEST_CODE,
    OP_DYNAMIC_FORM_SEND_EMAIL_CODE,
    OP_DYNAMIC_FORM_SEND_PHONE_CODE,
    SMS_OPERATIONS,
)
from apps.authn.tests.helpers import bearer_header, create_test_member
from apps.authn.tests.helpers.send_verification import CHALLENGE_PATH


class DynamicFormDestinationTests(TestCase):
    def test_operation_sets(self):
        self.assertNotIn(OP_DYNAMIC_FORM_SEND_EMAIL_CODE, AUTHENTICATED_OPERATIONS)
        self.assertNotIn(OP_DYNAMIC_FORM_SEND_PHONE_CODE, AUTHENTICATED_OPERATIONS)
        self.assertIn(OP_DYNAMIC_FORM_SEND_PHONE_CODE, SMS_OPERATIONS)
        self.assertIn(OP_ACCOUNT_UPDATE_REQUEST_CODE, AUTHENTICATED_OPERATIONS)
        self.assertNotIn(OP_ACCOUNT_UPDATE_REQUEST_CODE, SMS_OPERATIONS)

    def test_email_and_phone_normalization(self):
        self.assertEqual(normalize_dynamic_form_destination("email", "  Ada@Example.COM "), "ada@example.com")
        for raw in ("2095550100", "(209) 555-0100", "+1 209 555 0100", "12095550100", "+1 (209) 555.0100"):
            with self.subTest(raw=raw):
                self.assertEqual(normalize_dynamic_form_destination("phone", raw), "+12095550100")

    def test_invalid_destinations_are_refused(self):
        for kind, raw in (
            ("email", "not-an-email"),
            ("email", None),
            ("email", "a@localhost"),  # the form's answer rules refuse it, so no code is sent to it
            ("phone", "555-0100"),
            ("phone", "+442079460000"),
            ("phone", "1095550100"),
            ("phone", "209-555-0100 ext 7"),  # letters are refused, never silently dropped
            ("phone", "2O9-555-0100"),
            ("phone", "209/555/0100"),
            ("email", "a" * 250 + "@example.com"),  # longer than any challenge or contact can hold
            ("fax", "2095550100"),
        ):
            with self.subTest(kind=kind, raw=raw), self.assertRaises(ValidationError) as caught:
                normalize_dynamic_form_destination(kind, raw)
            self.assertIn("destination", caught.exception.detail)


@override_settings(SEND_VERIFICATION_TEST_AUTOSOLVE=False, SEND_VERIFICATION_MODE="enforce")
class FormAndStepUpChallengeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.member = create_test_member("owner@example.com")
        self.email = ContactEmail.objects.get(member=self.member)
        self.unverified = ContactEmail.objects.create(
            member=self.member, email_address="pending@example.com", email_type="secondary"
        )
        self.phone = ContactPhone.objects.create(member=self.member, phone_number="2095550111", verified=True)
        other = create_test_member("other@example.com")
        self.foreign = ContactEmail.objects.get(member=other)

    def challenge(self, data):
        return self.client.post(CHALLENGE_PATH, data, format="json")

    def row(self, response):
        row = SendVerificationChallenge.objects.get(pk=response.data["challenge_id"])
        return row.principal_type, row.destination_kind, row.destination_normalized

    def test_form_operations_work_for_guests_and_bind_the_session(self):
        response = self.challenge({"operation": OP_DYNAMIC_FORM_SEND_EMAIL_CODE, "destination": "Guest@Example.com"})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.row(response), ("session", "email", "guest@example.com"))

        response = self.challenge({"operation": OP_DYNAMIC_FORM_SEND_PHONE_CODE, "destination": "(209) 555-0100"})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.row(response), ("session", "phone", "+12095550100"))

    def test_form_operations_refuse_bad_destinations_without_a_row(self):
        response = self.challenge({"operation": OP_DYNAMIC_FORM_SEND_PHONE_CODE, "destination": "12345"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("destination", response.data)
        self.assertFalse(SendVerificationChallenge.objects.exists())

    def test_account_update_needs_a_member(self):
        response = self.challenge(
            {"operation": OP_ACCOUNT_UPDATE_REQUEST_CODE, "contact_kind": "email", "contact_id": str(self.email.pk)}
        )
        self.assertEqual(response.status_code, 401)

    def test_account_update_resolves_the_members_verified_contacts(self):
        self.client.credentials(HTTP_AUTHORIZATION=bearer_header(self.member))
        response = self.challenge(
            {"operation": OP_ACCOUNT_UPDATE_REQUEST_CODE, "contact_kind": "email", "contact_id": str(self.email.pk)}
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.row(response), ("member", "email", "owner@example.com"))

        response = self.challenge(
            {"operation": OP_ACCOUNT_UPDATE_REQUEST_CODE, "contact_kind": "phone", "contact_id": str(self.phone.pk)}
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.row(response), ("member", "phone", "+12095550111"))

    def test_account_update_refuses_unverified_foreign_or_unknown_contacts(self):
        self.client.credentials(HTTP_AUTHORIZATION=bearer_header(self.member))
        for kind, contact_id in (
            ("email", self.unverified.pk),
            ("email", self.foreign.pk),
            ("phone", self.email.pk),
            ("email", uuid.uuid4()),
            ("email", "not-a-uuid"),
            ("sms", self.phone.pk),
        ):
            with self.subTest(kind=kind, contact_id=contact_id):
                response = self.challenge(
                    {"operation": OP_ACCOUNT_UPDATE_REQUEST_CODE, "contact_kind": kind, "contact_id": str(contact_id)}
                )
                self.assertEqual(response.status_code, 400, response.data)
                self.assertIn("contact_id", response.data)
                self.assertNotIn("other@example.com", str(response.data))
        self.assertFalse(SendVerificationChallenge.objects.exists())
