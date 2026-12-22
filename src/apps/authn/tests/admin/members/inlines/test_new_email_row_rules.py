"""New contact-email inline rows: a primary only when the member has none and it is verified."""

from types import SimpleNamespace

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase

from apps.authn.admin.members.inlines.contacts import (
    PRIMARY_EMAIL_INLINE_PROMOTION_ERROR,
    PRIMARY_EMAIL_INLINE_UNVERIFIED_ERROR,
    _check_new_email_row,
    _validate_contact_email_rows,
)
from apps.authn.models import ContactEmail, Member
from apps.authn.services.email.challenges.verify import _transition_values


def new_row(**cleaned):
    return SimpleNamespace(cleaned_data=cleaned, instance=ContactEmail())


class NewEmailRowRuleTests(SimpleTestCase):
    def test_second_primary_is_refused(self):
        with self.assertRaisesMessage(ValidationError, PRIMARY_EMAIL_INLINE_PROMOTION_ERROR):
            _check_new_email_row(new_row(email_type="primary", verified=True), member_has_primary=True)

    def test_unverified_first_primary_is_refused(self):
        for cleaned in ({"email_type": "primary"}, {"email_type": "primary", "verified": False}):
            with self.subTest(cleaned=cleaned):
                with self.assertRaisesMessage(ValidationError, PRIMARY_EMAIL_INLINE_UNVERIFIED_ERROR):
                    _check_new_email_row(new_row(**cleaned), member_has_primary=False)

    def test_allowed_new_rows(self):
        allowed = (
            ({"email_type": "primary", "verified": True}, False),
            ({"email_type": "secondary"}, True),
            ({"email_type": "primary", "verified": False, "DELETE": True}, True),
        )
        for cleaned, has_primary in allowed:
            with self.subTest(cleaned=cleaned, has_primary=has_primary):
                self.assertIsNone(_check_new_email_row(new_row(**cleaned), member_has_primary=has_primary))

    def test_unsupported_target_status_is_a_programming_error(self):
        with self.assertRaisesMessage(ValueError, "Unsupported email challenge target status: expired"):
            _transition_values("expired", now=None)


class ValidateContactEmailRowsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.member = Member.objects.create_user(password="StrongPass123!", is_active=True)
        ContactEmail.objects.create(member=self.member, email_address="first@example.com", verified=True)

    def formset(self, *forms):
        return SimpleNamespace(instance=self.member, forms=list(forms))

    def test_invalid_forms_without_cleaned_data_are_skipped(self):
        invalid = SimpleNamespace(instance=ContactEmail())

        self.assertIsNone(_validate_contact_email_rows(self.formset(invalid)))

    def test_new_primary_for_a_member_with_one_is_refused(self):
        with self.assertRaisesMessage(ValidationError, PRIMARY_EMAIL_INLINE_PROMOTION_ERROR):
            _validate_contact_email_rows(self.formset(new_row(email_type="primary", verified=True)))
