"""Refusing an expired verified grant keeps it marked expired (it used to roll back with the raise)."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.test import TestCase
from django.utils import timezone

from apps.authn.models import PhoneVerificationChallenge
from apps.authn.services.sms import PhoneVerificationInvalid, consume_verified_phone_challenge

Member = get_user_model()


class ExpiredGrantPersistsTests(TestCase):
    def test_expired_grant_row_is_expired_after_the_refusal(self):
        member = Member.objects.create_user(password="StrongPass123!", is_active=True)
        challenge = PhoneVerificationChallenge.objects.create(
            phone_number="+12095550100",
            purpose=PhoneVerificationChallenge.Purpose.EVENT_REGISTRATION,
            member=member,
            context_identifier="event-registration:event-1",
            code_hash=make_password("123456"),
            status=PhoneVerificationChallenge.Status.VERIFIED,
            verified_at=timezone.now() - timedelta(minutes=20),
            expires_at=timezone.now() - timedelta(minutes=10),
        )
        with self.assertRaises(PhoneVerificationInvalid):
            consume_verified_phone_challenge(
                phone_number="+12095550100",
                purpose=PhoneVerificationChallenge.Purpose.EVENT_REGISTRATION,
                member=member,
                context_identifier="event-registration:event-1",
                challenge_id=challenge.pk,
            )
        challenge.refresh_from_db()
        self.assertEqual(challenge.status, PhoneVerificationChallenge.Status.EXPIRED)
