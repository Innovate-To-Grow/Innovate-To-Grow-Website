"""Phone codes and verified grants are refused for malformed ids, missing input, expiry and other members."""

from datetime import timedelta

from django.contrib.auth.hashers import make_password
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.authn.models import Member, PhoneVerificationChallenge
from apps.authn.services.sms.sns_verify import (
    PhoneVerificationInvalid,
    check_phone_verification,
    consume_verified_phone_challenge,
)

PHONE = "+12025550147"
PURPOSE = PhoneVerificationChallenge.Purpose.EVENT_REGISTRATION
CONTEXT = "event-registration:event-1"
Status = PhoneVerificationChallenge.Status


class _PhoneGrantCase(TestCase):
    def setUp(self):
        cache.clear()
        self.member = Member.objects.create_user(password="StrongPass123!", is_active=True)

    def challenge(self, *, status=Status.PENDING, expires_in=timedelta(minutes=5), **overrides):
        now = timezone.now()
        values = {
            "phone_number": PHONE,
            "purpose": PURPOSE,
            "member": self.member,
            "context_identifier": CONTEXT,
            "code_hash": make_password("123456"),
            "status": status,
            "expires_at": now + expires_in,
            "verified_at": now if status == Status.VERIFIED else None,
        }
        values.update(overrides)
        return PhoneVerificationChallenge.objects.create(**values)

    def consume(self, **overrides):
        kwargs = {"phone_number": PHONE, "purpose": PURPOSE, "member": self.member, "context_identifier": CONTEXT}
        kwargs.update(overrides)
        return consume_verified_phone_challenge(**kwargs)


class ConsumeVerifiedPhoneGrantTests(_PhoneGrantCase):
    def test_malformed_challenge_id_is_refused_without_consuming(self):
        grant = self.challenge(status=Status.VERIFIED)

        with self.assertRaisesMessage(PhoneVerificationInvalid, "Verification proof is invalid or has expired."):
            self.consume(challenge_id="not-a-uuid")

        grant.refresh_from_db()
        self.assertEqual(grant.status, Status.VERIFIED)

    def test_without_challenge_id_the_live_grant_is_consumed_once(self):
        spent = self.challenge(status=Status.CONSUMED, verified_at=timezone.now() - timedelta(minutes=2))
        live = self.challenge(status=Status.VERIFIED)

        consumed = self.consume()

        self.assertEqual(consumed.pk, live.pk)
        live.refresh_from_db()
        self.assertEqual(live.status, Status.CONSUMED)
        self.assertIsNotNone(live.consumed_at)
        with self.assertRaises(PhoneVerificationInvalid):
            self.consume()
        spent.refresh_from_db()
        self.assertEqual(spent.status, Status.CONSUMED)

    def test_expired_grant_is_refused_and_never_consumed(self):
        grant = self.challenge(status=Status.VERIFIED, expires_in=timedelta(seconds=-1))

        with self.assertRaises(PhoneVerificationInvalid):
            self.consume(challenge_id=grant.pk)

        grant.refresh_from_db()
        # The service's "mark expired" write is rolled back with its own atomic block when it raises,
        # so only the refusal and the absence of consumption are observable.
        self.assertNotEqual(grant.status, Status.CONSUMED)
        self.assertIsNone(grant.consumed_at)

    def test_grant_of_another_member_or_context_is_refused(self):
        grant = self.challenge(status=Status.VERIFIED)
        other = Member.objects.create_user(password="StrongPass123!", is_active=True)

        for overrides in ({"member": other}, {"context_identifier": "event-registration:event-2"}):
            with self.subTest(overrides=list(overrides)), self.assertRaises(PhoneVerificationInvalid):
                self.consume(challenge_id=grant.pk, **overrides)
        grant.refresh_from_db()
        self.assertEqual(grant.status, Status.VERIFIED)

    def test_compatibility_context_is_accepted(self):
        grant = self.challenge(status=Status.VERIFIED, context_identifier="legacy-context")

        consumed = self.consume(challenge_id=grant.pk, compatibility_context_identifiers=("legacy-context",))

        self.assertEqual(consumed.status, Status.CONSUMED)

    def test_pending_code_is_not_a_grant(self):
        pending = self.challenge()

        with self.assertRaises(PhoneVerificationInvalid):
            self.consume(challenge_id=pending.pk)


class CheckPhoneVerificationInputTests(_PhoneGrantCase):
    def check(self, phone_number, **kwargs):
        return check_phone_verification(phone_number, "123456", purpose=PURPOSE, **kwargs)

    def test_malformed_challenge_id_is_invalid_and_costs_no_attempt(self):
        pending = self.challenge()

        with self.assertRaises(PhoneVerificationInvalid):
            self.check(PHONE, challenge_id="not-a-uuid")

        pending.refresh_from_db()
        self.assertEqual((pending.status, pending.attempts), (Status.PENDING, 0))

    def test_neither_phone_nor_challenge_id_is_invalid(self):
        pending = self.challenge()

        with self.assertRaises(PhoneVerificationInvalid):
            self.check(None)

        pending.refresh_from_db()
        self.assertEqual(pending.status, Status.PENDING)

    def test_challenge_id_with_a_different_phone_is_invalid(self):
        pending = self.challenge()

        with self.assertRaises(PhoneVerificationInvalid):
            self.check("+12025550148", challenge_id=pending.pk)

        pending.refresh_from_db()
        self.assertEqual(pending.status, Status.PENDING)

    def test_challenge_id_alone_verifies_its_own_challenge(self):
        pending = self.challenge()

        approved = self.check(None, challenge_id=str(pending.pk), member=self.member)

        self.assertEqual(approved.pk, pending.pk)
        self.assertEqual(approved.status, Status.CONSUMED)
