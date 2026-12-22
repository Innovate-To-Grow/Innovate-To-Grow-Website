"""One-time consumption of email challenges and verification tokens, scoped to their member and context."""

from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.authn.models import Member
from apps.authn.models.security import EmailAuthChallenge
from apps.authn.services.email.challenges import (
    AuthChallengeInvalid,
    consume_login_or_registration_challenge,
    consume_verification_token,
    mark_challenge_verified,
)
from apps.authn.tests.services.email.challenges.test_email_challenges_verify import (
    PURPOSE,
    _make_challenge,
    _make_member,
)

Status = EmailAuthChallenge.Status


class ConsumeLoginOrRegistrationChallengeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.member = _make_member()

    def test_pending_challenge_is_consumed_exactly_once(self):
        challenge = _make_challenge(self.member)

        consume_login_or_registration_challenge(challenge)

        self.assertEqual(challenge.status, Status.CONSUMED)
        challenge.refresh_from_db()
        self.assertEqual(challenge.status, Status.CONSUMED)
        with self.assertRaises(AuthChallengeInvalid):
            consume_login_or_registration_challenge(challenge)

    def test_expired_pending_challenge_is_marked_expired_and_refused(self):
        challenge = _make_challenge(self.member, expires_at=timezone.now() - timedelta(seconds=1))

        with self.assertRaisesMessage(AuthChallengeInvalid, "invalid or has expired"):
            consume_login_or_registration_challenge(challenge)

        challenge.refresh_from_db()
        self.assertEqual(challenge.status, Status.EXPIRED)

    def test_non_pending_challenge_is_refused_and_left_alone(self):
        for status in (Status.VERIFIED, Status.EXPIRED):
            with self.subTest(status=status):
                challenge = _make_challenge(self.member, status=status)
                with self.assertRaises(AuthChallengeInvalid):
                    consume_login_or_registration_challenge(challenge)
                challenge.refresh_from_db()
                self.assertEqual(challenge.status, status)


class MarkChallengeVerifiedRaceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.member = _make_member()

    def test_challenge_expiring_between_lock_and_update_is_refused(self):
        challenge = _make_challenge(self.member)
        later = challenge.expires_at + timedelta(seconds=1)

        with patch("apps.authn.services.email.challenges.consume.timezone.now", return_value=later):
            with self.assertRaises(AuthChallengeInvalid):
                mark_challenge_verified(challenge)

        challenge.refresh_from_db()
        self.assertEqual(challenge.status, Status.PENDING)
        self.assertFalse(challenge.verification_token_hash)

    def test_expired_challenge_cannot_be_verified(self):
        challenge = _make_challenge(self.member, expires_at=timezone.now() - timedelta(seconds=1))

        with self.assertRaises(AuthChallengeInvalid):
            mark_challenge_verified(challenge)


class ConsumeVerificationTokenScopeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.member = _make_member()
        self.challenge = _make_challenge(self.member, context_identifier="event-1")
        self.token = mark_challenge_verified(self.challenge)

    def assert_refused(self, **scope):
        kwargs = {"purpose": PURPOSE, "verification_token": self.token, **scope}
        with self.assertRaisesMessage(AuthChallengeInvalid, "Verification token is invalid or has expired."):
            consume_verification_token(**kwargs)
        self.challenge.refresh_from_db()
        self.assertEqual(self.challenge.status, Status.VERIFIED)

    def test_token_of_one_member_cannot_be_spent_by_another(self):
        other = Member.objects.create_user(password="StrongPass123!", is_active=True)

        self.assert_refused(member=other)

    def test_token_is_bound_to_purpose_email_context_and_challenge(self):
        other_challenge = _make_challenge(self.member)
        cases = [
            {"purpose": EmailAuthChallenge.Purpose.PASSWORD_RESET},
            {"target_email": "someone-else@example.com"},
            {"context_identifier": "event-2"},
            {"challenge_id": other_challenge.pk},
        ]
        for scope in cases:
            with self.subTest(scope=scope):
                self.assert_refused(**scope)

    def test_token_without_member_scope_is_matched_by_case_insensitive_email(self):
        consumed = consume_verification_token(
            purpose=PURPOSE,
            verification_token=self.token,
            target_email="USER@Example.com",
            context_identifier="event-1",
            challenge_id=self.challenge.pk,
        )

        self.assertEqual(consumed.pk, self.challenge.pk)
        self.challenge.refresh_from_db()
        self.assertEqual(self.challenge.status, Status.CONSUMED)
        self.assert_refused_after_use()

    def assert_refused_after_use(self):
        with self.assertRaises(AuthChallengeInvalid):
            consume_verification_token(purpose=PURPOSE, verification_token=self.token, member=self.member)
