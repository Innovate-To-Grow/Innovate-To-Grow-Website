"""A member cannot park an address or number they never proved, and re-adding one's own address is not an attack."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.authn.models import ContactEmail, ContactPhone
from apps.authn.services import AuthChallengeInvalid, create_contact_email, create_contact_phone
from apps.authn.services.contacts.phone_auth import resolve_or_create_member_by_phone
from apps.authn.services.email.auth_email import registration_email_conflicts
from apps.authn.views.auth.codes.completion import _mark_contact_email_verified

Member = get_user_model()
ISSUE = "apps.authn.services.contacts.contact_emails.issue_email_challenge"


class UnprovenEmailClaimTests(TestCase):
    def setUp(self):
        self.squatter = Member.objects.create_user(password="StrongPass123!", is_active=True)
        self.owner = Member.objects.create_user(password=None, is_active=False, registration_pending=True)

    def test_parked_address_does_not_block_registration_and_is_released_on_verification(self):
        with patch(ISSUE):
            create_contact_email(member=self.squatter, email_address="owner@example.com")
        self.assertFalse(registration_email_conflicts("owner@example.com"))
        with patch("apps.authn.services.email.send_email.send_verification_email"):
            response = APIClient().post("/authn/email-auth/request-code/", {"email": "owner@example.com"})
        self.assertEqual(response.status_code, 202)
        owner_row = ContactEmail.objects.get(email_address="owner@example.com")
        self.assertNotEqual(owner_row.member_id, self.squatter.pk)
        _mark_contact_email_verified(owner_row.member, "owner@example.com")
        rows = ContactEmail.objects.filter(email_address="owner@example.com")
        self.assertEqual([row.verified for row in rows], [True])

    def test_staff_or_import_rows_still_block(self):
        ContactEmail.objects.create(member=self.squatter, email_address="held@example.com", email_type="primary")
        self.assertTrue(registration_email_conflicts("held@example.com"))

    def test_verified_self_added_row_blocks(self):
        with patch(ISSUE):
            row = create_contact_email(member=self.squatter, email_address="mine@example.com")
        ContactEmail.objects.filter(pk=row.pk).update(verified=True)
        self.assertTrue(registration_email_conflicts("mine@example.com"))

    def test_readding_own_unverified_address_resends_without_security_notice(self):
        with patch(ISSUE):
            row = create_contact_email(member=self.squatter, email_address="second@example.com")
        with (
            patch(ISSUE) as issue,
            patch("apps.authn.services.contacts.contact_emails._notify_email_owner_in_background") as notify,
        ):
            again = create_contact_email(member=self.squatter, email_address="Second@Example.com")
        self.assertEqual(again.pk, row.pk)
        issue.assert_called_once()
        notify.assert_not_called()

    def test_readding_own_verified_address_is_refused_without_notice(self):
        ContactEmail.objects.create(
            member=self.squatter, email_address="done@example.com", email_type="primary", verified=True
        )
        with patch("apps.authn.services.contacts.contact_emails._notify_email_owner_in_background") as notify:
            with self.assertRaises(AuthChallengeInvalid):
                create_contact_email(member=self.squatter, email_address="done@example.com")
        notify.assert_not_called()


class UnprovenPhoneClaimTests(TestCase):
    def test_proven_holder_replaces_a_parked_unverified_number(self):
        squatter = Member.objects.create_user(password="StrongPass123!", is_active=True)
        create_contact_phone(member=squatter, phone_number="2095550123", region="1-US")
        member, flow = resolve_or_create_member_by_phone("2095550123")
        self.assertEqual(flow, "register")
        self.assertNotEqual(member.pk, squatter.pk)
        contact = ContactPhone.objects.get(phone_number="2095550123")
        self.assertEqual((contact.member_id, contact.verified), (member.pk, True))

    def test_staff_saved_unverified_number_still_refuses_sign_in(self):
        holder = Member.objects.create_user(password="StrongPass123!", is_active=True)
        ContactPhone.objects.create(member=holder, phone_number="2095550124", verified=False)
        from apps.authn.services.contacts.phone_auth import PhoneNotVerified

        with self.assertRaises(PhoneNotVerified):
            resolve_or_create_member_by_phone("2095550124")
