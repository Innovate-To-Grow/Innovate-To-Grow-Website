"""ensure_default_admin refuses blank inputs and an address claimed concurrently without an Admin owner."""

import io
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apps.authn.management.commands.ensure_default_admin import Command
from apps.authn.models import ContactEmail

PASSWORD_ENV = {"DJANGO_SUPERUSER_PASSWORD": "safe-demo-password"}


class EnsureDefaultAdminInputTests(TestCase):
    def test_blank_email_is_refused(self):
        for email in ("", "   "):
            with self.subTest(email=email), patch.dict("os.environ", PASSWORD_ENV):
                with self.assertRaisesMessage(CommandError, "--email or DJANGO_SUPERUSER_EMAIL is required."):
                    call_command(Command(), yes=True, email=email, stdout=io.StringIO())
        self.assertFalse(get_user_model().objects.exists())

    def test_blank_password_env_name_is_refused(self):
        with patch.dict("os.environ", PASSWORD_ENV):
            with self.assertRaisesMessage(CommandError, "--password-env is required."):
                call_command(Command(), yes=True, email="demo-admin@example.com", password_env=" ")
        self.assertFalse(get_user_model().objects.exists())

    def test_blank_names_fall_back_to_the_defaults(self):
        with patch.dict("os.environ", PASSWORD_ENV):
            call_command(
                Command(),
                yes=True,
                email=" Demo-Admin@Example.com ",
                first_name=" ",
                last_name="",
                stdout=io.StringIO(),
            )

        contact = ContactEmail.objects.get(email_address="demo-admin@example.com")
        self.assertTrue(contact.member.first_name)
        self.assertTrue(contact.member.last_name)
        self.assertTrue(contact.member.is_staff)

    def test_address_claimed_concurrently_without_an_owner_is_refused_and_rolled_back(self):
        unowned = ContactEmail.objects.create(member=None, email_address="race@example.com", verified=False)

        with (
            patch.object(Command, "_find_contact_for_update", side_effect=[None, unowned]),
            patch.dict("os.environ", PASSWORD_ENV),
            self.assertRaisesMessage(CommandError, "claimed concurrently without a valid admin owner"),
        ):
            call_command(Command(), yes=True, email="race@example.com", stdout=io.StringIO())

        self.assertFalse(get_user_model().objects.exists())
        unowned.refresh_from_db()
        self.assertIsNone(unowned.member_id)
        self.assertFalse(unowned.verified)
