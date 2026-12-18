"""Migration 0028: form and account-update purposes, guest email challenges, and the step-up grant table."""

from io import StringIO

from django.contrib.auth.hashers import make_password
from django.core.cache import cache
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase

from apps.authn.models import AccountStepUpGrant, EmailAuthChallenge, PhoneVerificationChallenge
from apps.authn.tests.helpers import create_test_member

MIGRATION = ("authn", "0028_dynamic_form_purposes_step_up_grant")
PREVIOUS = ("authn", "0027_contact_self_added")


class DynamicFormPurposesMigrationTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_both_challenge_models_know_the_new_purposes(self):
        for model in (EmailAuthChallenge, PhoneVerificationChallenge):
            with self.subTest(model=model.__name__):
                self.assertIn("dynamic_form", model.Purpose.values)
                self.assertIn("account_update", model.Purpose.values)
                self.assertEqual(model.GUEST_PURPOSES, frozenset({"dynamic_form"}))

    def test_models_match_the_migrations(self):
        out = StringIO()
        call_command("makemigrations", "authn", "--check", "--dry-run", stdout=out)
        self.assertIn("No changes detected", out.getvalue())

    def test_state_before_and_after(self):
        loader = MigrationExecutor(connection).loader
        before = loader.project_state([PREVIOUS]).apps
        after = loader.project_state([MIGRATION]).apps
        self.assertFalse(before.get_model("authn", "EmailAuthChallenge")._meta.get_field("member").null)
        self.assertTrue(after.get_model("authn", "EmailAuthChallenge")._meta.get_field("member").null)
        names = {c.name for c in after.get_model("authn", "EmailAuthChallenge")._meta.constraints}
        self.assertIn("email_challenge_member_or_guest_purpose", names)
        self.assertIn("accountstepupgrant", after.all_models["authn"])
        self.assertNotIn("accountstepupgrant", before.all_models["authn"])

    def test_an_older_writer_still_inserts_member_rows(self):
        old_challenge = (
            MigrationExecutor(connection).loader.project_state([PREVIOUS]).apps.get_model("authn", "EmailAuthChallenge")
        )
        member = create_test_member("legacy@example.com")
        row = old_challenge.objects.create(
            member_id=member.pk,
            purpose="login",
            target_email="legacy@example.com",
            code_hash=make_password("123456"),
            expires_at=EmailAuthChallenge.default_expiry(),
        )
        self.assertEqual(EmailAuthChallenge.objects.get(pk=row.pk).member_id, member.pk)

    def test_grant_repr_holds_no_personal_data(self):
        member = create_test_member("private@example.com", first_name="Private", last_name="Person")
        grant = AccountStepUpGrant.objects.create(
            member=member, secret_hash="0" * 64, channel="email", expires_at=EmailAuthChallenge.default_expiry()
        )
        self.assertTrue(grant.is_active)
        self.assertNotIn("private", str(grant).lower())
        self.assertNotIn("Person", str(grant))
