"""Form-scoped proofs of one respondent survive another respondent's sends to the same phone number or address."""

import uuid
from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.authn.models import EmailAuthChallenge, PhoneVerificationChallenge
from apps.authn.services.email.challenges import (
    MAX_CHALLENGES_PER_HOUR,
    AuthChallengeThrottled,
    issue_email_challenge,
)
from apps.authn.services.sms import check_phone_verification, start_phone_verification
from apps.authn.tests.helpers import create_test_member
from apps.authn.tests.helpers.sms_provider import SMS_CODE, patch_sms_provider

PHONE = "+12095550143"
EMAIL = "victim@example.com"
SEND = "apps.authn.services.email.send_email.send_verification_email"


def _context() -> str:
    return f"dynamic-form:{uuid.uuid4().hex[:48]}"


class PhoneFormProofIsolationTests(TestCase):
    def setUp(self):
        cache.clear()
        patch_sms_provider(self)
        self.purpose = PhoneVerificationChallenge.Purpose.DYNAMIC_FORM

    def _start(self, context, member=None):
        return start_phone_verification(PHONE, purpose=self.purpose, member=member, context_identifier=context)[
            "challenge_id"
        ]

    def test_a_strangers_send_keeps_another_respondents_verified_proof(self):
        mine = _context()
        challenge_id = self._start(mine)
        check_phone_verification(
            PHONE, SMS_CODE, challenge_id=challenge_id, purpose=self.purpose, context_identifier=mine, consume=False
        )
        self._start(_context())
        self._start(_context(), member=create_test_member("other@example.com"))
        status = PhoneVerificationChallenge.objects.get(pk=challenge_id).status
        self.assertEqual(status, PhoneVerificationChallenge.Status.VERIFIED)

    def test_a_new_send_still_replaces_the_callers_own_earlier_code(self):
        mine = _context()
        first = self._start(mine)
        self._start(mine)
        status = PhoneVerificationChallenge.objects.get(pk=first).status
        self.assertEqual(status, PhoneVerificationChallenge.Status.EXPIRED)


class EmailFormProofIsolationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.purpose = EmailAuthChallenge.Purpose.DYNAMIC_FORM

    def _issue(self, context):
        with patch(SEND):
            return issue_email_challenge(
                member=None, purpose=self.purpose, target_email=EMAIL, context_identifier=context
            )

    def test_another_guests_sends_do_not_spend_this_guests_hourly_count_or_cooldown(self):
        stranger = _context()
        for _ in range(MAX_CHALLENGES_PER_HOUR):
            challenge = self._issue(stranger)
            EmailAuthChallenge.objects.filter(pk=challenge.pk).update(
                last_sent_at=timezone.now() - timedelta(minutes=5)
            )
        with self.assertRaises(AuthChallengeThrottled):
            self._issue(stranger)
        self.assertEqual(self._issue(_context()).target_email, EMAIL)

    def test_the_callers_own_resend_cooldown_still_applies(self):
        mine = _context()
        self._issue(mine)
        with self.assertRaises(AuthChallengeThrottled):
            self._issue(mine)
