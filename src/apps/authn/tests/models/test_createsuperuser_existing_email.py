"""``createsuperuser --email`` refuses an address already in use and never leaves an Admin without an email."""

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import TestCase

from apps.authn.models import ContactEmail

Member = get_user_model()


class CreateSuperuserExistingEmailTests(TestCase):
    def setUp(self):
        owner = Member.objects.create_user(password="StrongPass123!", is_active=True)
        ContactEmail.objects.create(member=owner, email_address="Taken@Example.org", email_type="primary")

    def _create(self, interactive):
        call_command(
            "createsuperuser",
            interactive=interactive,
            email="taken@example.org",
            password="StrongPass123!",
            first_name="A",
            last_name="B",
        )

    def test_interactive_with_taken_email_is_refused_and_creates_nobody(self):
        with self.assertRaises(CommandError):
            self._create(interactive=True)
        self.assertFalse(Member.objects.filter(is_staff=True).exists())
        self.assertEqual(ContactEmail.objects.count(), 1)
