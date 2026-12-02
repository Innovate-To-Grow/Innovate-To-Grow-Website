"""The Contact Emails admin form refuses to give a member an unverified primary, like the member page (s01-06)."""

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.authn.admin.members.contact.email_form import ContactEmailAdminForm
from apps.authn.models import ContactEmail

Member = get_user_model()


class EmailFormUnverifiedPrimaryTests(TestCase):
    def setUp(self):
        self.member = Member.objects.create_user(password="StrongPass123!", is_active=True)

    def _form(self, instance=None, **data):
        base = {"member": self.member.pk, "email_address": "pat@example.org", "email_type": "primary"}
        return ContactEmailAdminForm(data={**base, **data}, instance=instance)

    def test_adding_an_unverified_primary_for_a_member_is_refused(self):
        form = self._form()
        self.assertFalse(form.is_valid())
        self.assertIn("must be marked verified", str(form.errors))

    def test_adding_a_verified_primary_is_allowed(self):
        self.assertTrue(self._form(verified="on").is_valid())

    def test_adding_an_unverified_secondary_is_allowed(self):
        self.assertTrue(self._form(email_type="secondary").is_valid())

    def test_linking_an_unlinked_unverified_primary_row_is_refused(self):
        row = ContactEmail.objects.create(member=None, email_address="orphan@example.org", email_type="primary")
        form = self._form(instance=row, email_address="orphan@example.org")
        self.assertFalse(form.is_valid())
        self.assertIn("must be marked verified", str(form.errors))
