"""Profile edits behind a step-up grant: allowlist, optimistic concurrency, validation and the admin history."""

from datetime import timedelta

from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.authn.models import AccountStepUpGrant, ContactEmail, Member
from apps.authn.services.account import (
    ProfileConflict,
    ProfileUpdateInvalid,
    StepUpRequired,
    apply_verified_profile_update,
)
from apps.authn.services.account.step_up import _create_grant
from apps.authn.tests.helpers import create_test_member

CURRENT = {"first_name": "Ada", "middle_name": "", "last_name": "Lovelace", "organization": "UC Merced", "title": ""}
SESSION = "current-login"


class VerifiedProfileUpdateServiceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.member = create_test_member("ada@example.com", first_name="Ada", last_name="Lovelace")
        Member.objects.filter(pk=self.member.pk).update(organization="UC Merced")
        self.member.refresh_from_db()
        self.secret, _ = _create_grant(self.member, session_id=SESSION, channel="email")

    def apply(self, changes, expected=None, secret=None):
        return apply_verified_profile_update(
            member=self.member,
            session_id=SESSION,
            secret=self.secret if secret is None else secret,
            changes=changes,
            expected=CURRENT if expected is None else expected,
        )

    def history(self):
        return LogEntry.objects.filter(
            content_type=ContentType.objects.get_for_model(Member), object_id=str(self.member.pk)
        )

    def test_success_writes_the_member_and_the_history(self):
        saved = self.apply({"first_name": "  Augusta ", "organization": "Analytical Engines", "title": "Analyst"})

        fresh = Member.objects.get(pk=self.member.pk)
        self.assertEqual((saved.pk, fresh.first_name), (self.member.pk, "Augusta"))
        self.assertEqual(
            (fresh.organization, fresh.title, fresh.last_name), ("Analytical Engines", "Analyst", "Lovelace")
        )
        entry = self.history().get()
        self.assertEqual(entry.action_flag, CHANGE)
        self.assertEqual(entry.user_id, self.member.pk)
        self.assertEqual(
            entry.change_message, "Updated first name, organization, job title after a verified identity check."
        )
        self.assertNotIn("Augusta", entry.change_message)
        self.assertIsNotNone(AccountStepUpGrant.objects.get().last_used_at)

    def test_the_grant_allows_related_edits_until_it_expires(self):
        self.apply({"title": "Analyst"})
        self.apply({"title": "Lead"}, expected={**CURRENT, "title": "Analyst"})
        AccountStepUpGrant.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        with self.assertRaises(StepUpRequired):
            self.apply({"title": "Chief"}, expected={**CURRENT, "title": "Lead"})
        self.assertEqual(Member.objects.get(pk=self.member.pk).title, "Lead")

    def test_unchanged_values_write_nothing(self):
        self.apply({"first_name": "Ada"})
        self.assertFalse(self.history().exists())

    def test_only_allowlisted_fields(self):
        for changes in (
            {"email": "new@example.com"},
            {"is_staff": True},
            {"password": "x"},
            {"email_subscribe": False},
            {"first_name": "Eve", "is_active": False},
            {"profile_image": "data:image/png;base64,AA"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ProfileUpdateInvalid) as caught:
                self.apply(changes)
            self.assertIn("changes", caught.exception.errors)
        fresh = Member.objects.get(pk=self.member.pk)
        self.assertEqual((fresh.first_name, fresh.is_staff, fresh.is_active), ("Ada", False, True))
        self.assertTrue(ContactEmail.objects.get(member=self.member).subscribe)

    def test_every_changed_field_needs_an_expected_value(self):
        with self.assertRaises(ProfileUpdateInvalid) as caught:
            self.apply({"title": "Analyst"}, expected={"first_name": "Ada"})
        self.assertIn("expected", caught.exception.errors)
        with self.assertRaises(ProfileUpdateInvalid) as caught:
            self.apply({"title": "Analyst"}, expected={**CURRENT, "is_staff": False})
        self.assertIn("changes", caught.exception.errors)
        for expected in (["Ada"], {**CURRENT, "title": 5}):
            with self.subTest(expected=expected), self.assertRaises(ProfileUpdateInvalid) as caught:
                self.apply({"title": "Analyst"}, expected=expected)
            self.assertIn("expected", caught.exception.errors)

    def test_values_are_validated_like_the_profile(self):
        cases = (
            ({"first_name": "   "}, "first_name"),
            ({"last_name": None}, "last_name"),
            ({"organization": "x" * 256}, "organization"),
            ({"first_name": "x" * 151}, "first_name"),
            ({"title": 7}, "title"),
            ({"middle_name": "a\x00b"}, "middle_name"),
            ({"organization": "a\ud800b"}, "organization"),
            ({}, "changes"),
            ([], "changes"),
        )
        for changes, key in cases:
            with self.subTest(changes=changes), self.assertRaises(ProfileUpdateInvalid) as caught:
                self.apply(changes)
            self.assertIn(key, caught.exception.errors)
        self.assertFalse(self.history().exists())

    def test_a_stale_expected_value_is_a_conflict_with_the_current_values(self):
        Member.objects.filter(pk=self.member.pk).update(organization="Elsewhere")
        with self.assertRaises(ProfileConflict) as caught:
            self.apply({"title": "Analyst"}, expected={**CURRENT, "title": ""})
        self.assertEqual(caught.exception.current, {**CURRENT, "organization": "Elsewhere"})
        self.assertFalse(Member.objects.get(pk=self.member.pk).title)

    def test_no_grant_or_someone_elses_grant_is_refused(self):
        other = create_test_member("other@example.com")
        other_secret, _ = _create_grant(other, session_id=SESSION, channel="sms")
        for secret in ("", "wrong", other_secret):
            with self.subTest(secret=secret), self.assertRaises(StepUpRequired):
                self.apply({"title": "Analyst"}, secret=secret)
        self.assertFalse(Member.objects.get(pk=self.member.pk).title)
