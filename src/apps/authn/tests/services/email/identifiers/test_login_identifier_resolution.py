"""Login identifiers resolve only through verified contacts of (when required) active members; masking hides them."""

from types import SimpleNamespace

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from rest_framework.exceptions import NotAuthenticated

from apps.authn.models import ContactEmail, ContactPhone, Member
from apps.authn.services import resolve_login_identifier
from apps.authn.services.account.channel_select import mask_email, mask_phone
from apps.authn.services.send_verification.proofs.principal import principal_from_request
from apps.authn.services.send_verification.rules.constants import OP_DELETE_ACCOUNT_REQUEST_CODE, OP_LOGIN_REQUEST_CODE
from apps.authn.services.send_verification.rules.exceptions import SendVerificationUnavailable


class ResolveLoginIdentifierTests(TestCase):
    def setUp(self):
        cache.clear()
        self.member = Member.objects.create_user(password="StrongPass123!", is_active=True)
        ContactEmail.objects.create(member=self.member, email_address="person@example.com", verified=True)
        ContactPhone.objects.create(member=self.member, phone_number="2025550131", verified=True)
        self.inactive = Member.objects.create_user(password="StrongPass123!", is_active=False)
        ContactPhone.objects.create(member=self.inactive, phone_number="2025550132", verified=True)
        ContactPhone.objects.create(member=self.member, phone_number="2025550133", verified=False)

    def test_verified_phone_resolves_in_any_format(self):
        for identifier in ("+1 (202) 555-0131", "2025550131", "1-202-555-0131"):
            with self.subTest(identifier=identifier):
                resolved = resolve_login_identifier(identifier)
                self.assertEqual((resolved.member, resolved.via, resolved.e164), (self.member, "phone", "+12025550131"))

    def test_identifiers_without_usable_digits_resolve_nothing(self):
        for identifier in ("", "   ", None, "no digits here", "+1", "1"):
            with self.subTest(identifier=identifier):
                self.assertIsNone(resolve_login_identifier(identifier))

    def test_unverified_phone_never_resolves(self):
        self.assertIsNone(resolve_login_identifier("2025550133"))

    def test_inactive_members_phone_resolves_only_when_activity_is_not_required(self):
        self.assertIsNone(resolve_login_identifier("2025550132", require_active=True))
        self.assertEqual(resolve_login_identifier("2025550132").member, self.inactive)

    def test_email_identifier_resolves_case_insensitively(self):
        resolved = resolve_login_identifier("  PERSON@example.com ")

        self.assertEqual((resolved.member, resolved.via, resolved.email), (self.member, "email", "person@example.com"))
        self.assertIsNone(resolve_login_identifier("stranger@example.com"))


class MaskingTests(SimpleTestCase):
    def test_email_masking(self):
        cases = {
            "jane@example.com": "j•••@example.com",
            "j@example.com": "j@example.com",
            "@example.com": "•@example.com",
            "not-an-email": "not-an-email",
            "": "",
            None: "",
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(mask_email(value), expected)

    def test_phone_masking_keeps_only_the_last_four_digits(self):
        self.assertEqual(mask_phone("+12025550131"), "(•••) •••-0131")
        self.assertEqual(mask_phone(""), "")
        self.assertEqual(mask_phone("no digits"), "")


class PrincipalFromRequestTests(SimpleTestCase):
    def test_member_operation_needs_an_authenticated_user(self):
        for user in (None, SimpleNamespace(is_authenticated=False)):
            with self.subTest(user=user), self.assertRaises(NotAuthenticated):
                principal_from_request(SimpleNamespace(user=user), operation=OP_DELETE_ACCOUNT_REQUEST_CODE)

    def test_public_operation_without_a_session_is_unavailable(self):
        with self.assertRaisesMessage(SendVerificationUnavailable, "A verification session is required."):
            principal_from_request(SimpleNamespace(user=None), operation=OP_LOGIN_REQUEST_CODE)

    def test_public_operation_creates_a_session_when_missing(self):
        class Session:
            session_key = None

            def save(self):
                self.session_key = "fresh-session"

        principal_type, principal_key = principal_from_request(
            SimpleNamespace(user=None, session=Session()), operation=OP_LOGIN_REQUEST_CODE
        )

        self.assertEqual(principal_type, "session")
        self.assertNotIn("fresh-session", principal_key)
