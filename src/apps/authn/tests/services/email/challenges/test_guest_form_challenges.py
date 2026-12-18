"""Form-scoped email proofs (purpose ``dynamic_form``): guests without an account, members, and their isolation."""

import uuid
from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.authn.models import EmailAuthChallenge
from apps.authn.services.email.challenges import (
    AuthChallengeInvalid,
    consume_verification_token,
    issue_email_challenge,
    verify_email_code_and_mint_token,
)
from apps.authn.tests.helpers import create_test_member

PURPOSE = EmailAuthChallenge.Purpose.DYNAMIC_FORM
SEND = "apps.authn.services.email.send_email.send_verification_email"
CODE = "123456"


class GuestFormEmailChallengeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.email = "guest@example.com"
        self.context = f"dynamic-form:{uuid.uuid4().hex[:48]}"
        patcher = patch("apps.authn.services.email.challenges._random_code", return_value=CODE)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _issue(self, member=None, context=None, email=None):
        with patch(SEND) as send:
            challenge = issue_email_challenge(
                member=member,
                purpose=PURPOSE,
                target_email=email or self.email,
                context_identifier=context or self.context,
            )
        send.assert_called_once()
        self.assertEqual(send.call_args.kwargs["purpose"], PURPOSE)
        return challenge

    def _verify(self, challenge, **overrides):
        kwargs = {
            "purpose": PURPOSE,
            "target_email": self.email,
            "code": CODE,
            "member": None,
            "challenge_id": challenge.pk,
            "context_identifier": self.context,
        }
        kwargs.update(overrides)
        return verify_email_code_and_mint_token(**kwargs)

    def _consume(self, challenge, token, **overrides):
        kwargs = {
            "purpose": PURPOSE,
            "verification_token": token,
            "member": None,
            "target_email": self.email,
            "challenge_id": challenge.pk,
            "context_identifier": self.context,
        }
        kwargs.update(overrides)
        return consume_verification_token(**kwargs)

    def test_guest_issue_verify_and_consume_once(self):
        challenge = self._issue()
        self.assertIsNone(challenge.member_id)
        self.assertEqual(challenge.context_identifier, self.context)

        verified, token = self._verify(challenge)
        self.assertEqual(verified.pk, challenge.pk)
        consumed = self._consume(challenge, token)

        self.assertEqual(consumed.status, EmailAuthChallenge.Status.CONSUMED)
        with self.assertRaises(AuthChallengeInvalid):
            self._consume(challenge, token)

    def test_mismatched_context_or_destination_never_verifies(self):
        challenge = self._issue()
        for mismatch in (
            {"context_identifier": "dynamic-form:another-form"},
            {"target_email": "other@example.com"},
            {"challenge_id": uuid.uuid4()},
        ):
            with self.subTest(mismatch=mismatch), self.assertRaises(AuthChallengeInvalid):
                self._verify(challenge, **mismatch)
        challenge.refresh_from_db()
        self.assertEqual(challenge.status, EmailAuthChallenge.Status.PENDING)

    def test_a_malformed_challenge_id_is_invalid_not_a_server_error(self):
        challenge = self._issue()
        with self.assertRaises(AuthChallengeInvalid):
            self._verify(challenge, challenge_id="not-a-uuid")
        _, token = self._verify(challenge)
        for bad_id in ("not-a-uuid", "", 7):
            with self.subTest(bad_id=bad_id), self.assertRaises(AuthChallengeInvalid):
                self._consume(challenge, token, challenge_id=bad_id)
        self.assertEqual(self._consume(challenge, token).status, EmailAuthChallenge.Status.CONSUMED)

    def test_token_is_bound_to_its_context(self):
        challenge = self._issue()
        _, token = self._verify(challenge)
        with self.assertRaises(AuthChallengeInvalid):
            self._consume(challenge, token, context_identifier="dynamic-form:another-form")
        self.assertEqual(self._consume(challenge, token).pk, challenge.pk)

    def test_expired_code_and_expired_token_fail(self):
        challenge = self._issue()
        EmailAuthChallenge.objects.filter(pk=challenge.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        with self.assertRaises(AuthChallengeInvalid):
            self._verify(challenge)

        fresh = self._issue(context=self.context + "x")
        _, token = self._verify(fresh, context_identifier=self.context + "x")
        EmailAuthChallenge.objects.filter(pk=fresh.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        with self.assertRaises(AuthChallengeInvalid):
            self._consume(fresh, token, context_identifier=self.context + "x")

    def test_a_guest_cannot_answer_a_members_code_and_a_member_cannot_answer_a_guests(self):
        member = create_test_member("member@example.com")
        member_challenge = self._issue(member=member)
        with self.assertRaises(AuthChallengeInvalid):
            self._verify(member_challenge, member=None)

        guest_challenge = self._issue(email="second@example.com")
        with self.assertRaises(AuthChallengeInvalid):
            self._verify(guest_challenge, member=member, target_email="second@example.com")

    def test_member_bound_form_proof_round_trip(self):
        member = create_test_member("member@example.com")
        challenge = self._issue(member=member)
        _, token = self._verify(challenge, member=member)
        with self.assertRaises(AuthChallengeInvalid):
            self._consume(challenge, token, member=None)
        self.assertEqual(self._consume(challenge, token, member=member).member_id, member.pk)

    def test_guest_rows_never_satisfy_a_member_bound_purpose(self):
        challenge = self._issue()
        _, token = self._verify(challenge)
        for purpose in (EmailAuthChallenge.Purpose.PASSWORD_CHANGE, EmailAuthChallenge.Purpose.EVENT_REGISTRATION):
            with self.subTest(purpose=purpose), self.assertRaises(AuthChallengeInvalid):
                consume_verification_token(purpose=purpose, verification_token=token, challenge_id=challenge.pk)

    def test_guest_challenges_need_a_guest_purpose_and_a_context(self):
        with self.assertRaises(ValueError):
            issue_email_challenge(member=None, purpose=EmailAuthChallenge.Purpose.LOGIN, target_email=self.email)
        with self.assertRaises(ValueError):
            issue_email_challenge(member=None, purpose=PURPOSE, target_email=self.email)
        with self.assertRaises(ValueError):
            verify_email_code_and_mint_token(purpose=PURPOSE, target_email=self.email, code=CODE)
        with self.assertRaises(ValueError):
            consume_verification_token(purpose=PURPOSE, verification_token="x")
        self.assertFalse(EmailAuthChallenge.objects.exists())

    def test_database_refuses_a_member_less_row_for_a_member_bound_purpose(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            EmailAuthChallenge.objects.create(
                member=None,
                purpose=EmailAuthChallenge.Purpose.PASSWORD_RESET,
                target_email=self.email,
                expires_at=timezone.now() + timedelta(minutes=10),
            )
