"""Form-scoped phone proofs (purpose ``dynamic_form``): send, check into a verified grant, consume once at submit."""

import uuid
from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.authn.models import PhoneVerificationChallenge
from apps.authn.services.sms import (
    PhoneVerificationInvalid,
    check_phone_verification,
    consume_verified_phone_challenge,
    start_phone_verification,
)
from apps.authn.tests.helpers import create_test_member
from apps.authn.tests.helpers.sms_provider import SMS_CODE, WRONG_CODE, patch_sms_provider

PURPOSE = PhoneVerificationChallenge.Purpose.DYNAMIC_FORM
PHONE = "+12095550142"


class DynamicFormPhoneProofTests(TestCase):
    def setUp(self):
        cache.clear()
        self.publish = patch_sms_provider(self)
        self.context = f"dynamic-form:{uuid.uuid4().hex[:48]}"

    def _start(self, member=None):
        return start_phone_verification(PHONE, purpose=PURPOSE, member=member, context_identifier=self.context)

    def _check(self, challenge_id, *, code=SMS_CODE, member=None, context=None):
        return check_phone_verification(
            PHONE,
            code,
            challenge_id=challenge_id,
            purpose=PURPOSE,
            member=member,
            context_identifier=context or self.context,
            consume=False,
        )

    def _consume(self, challenge_id, *, member=None, context=None):
        return consume_verified_phone_challenge(
            phone_number=PHONE,
            purpose=PURPOSE,
            member=member,
            context_identifier=context or self.context,
            challenge_id=challenge_id,
        )

    def test_guest_start_check_and_consume_once(self):
        challenge_id = self._start()["challenge_id"]
        self.publish.assert_called_once()
        row = PhoneVerificationChallenge.objects.get(pk=challenge_id)
        self.assertIsNone(row.member_id)
        self.assertEqual(row.context_identifier, self.context)

        granted = self._check(challenge_id)
        self.assertEqual(granted.status, PhoneVerificationChallenge.Status.VERIFIED)
        self.assertEqual(self._consume(challenge_id).status, PhoneVerificationChallenge.Status.CONSUMED)
        with self.assertRaises(PhoneVerificationInvalid):
            self._consume(challenge_id)

    def test_wrong_code_or_mismatched_context_never_verifies(self):
        challenge_id = self._start()["challenge_id"]
        with self.assertRaises(PhoneVerificationInvalid):
            self._check(challenge_id, code=WRONG_CODE)
        with self.assertRaises(PhoneVerificationInvalid):
            self._check(challenge_id, context="dynamic-form:another-form")
        self.assertEqual(PhoneVerificationChallenge.objects.get(pk=challenge_id).attempts, 1)

    def test_a_form_code_is_never_checked_outside_a_form_context(self):
        challenge_id = self._start()["challenge_id"]
        for context in ("", None):
            with self.subTest(context=context), self.assertRaises(ValueError):
                check_phone_verification(
                    PHONE,
                    SMS_CODE,
                    challenge_id=challenge_id,
                    purpose=PURPOSE,
                    consume=False,
                    context_identifier=context,
                )
        self.assertEqual(PhoneVerificationChallenge.objects.get(pk=challenge_id).status, "pending")

    def test_grant_is_bound_to_its_context_and_expires(self):
        challenge_id = self._start()["challenge_id"]
        self._check(challenge_id)
        with self.assertRaises(PhoneVerificationInvalid):
            self._consume(challenge_id, context="dynamic-form:another-form")
        PhoneVerificationChallenge.objects.filter(pk=challenge_id).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        with self.assertRaises(PhoneVerificationInvalid):
            self._consume(challenge_id)

    def test_a_guest_cannot_check_or_consume_a_members_code(self):
        member = create_test_member("member@example.com")
        challenge_id = self._start(member=member)["challenge_id"]
        with self.assertRaises(PhoneVerificationInvalid):
            self._check(challenge_id, member=None)
        self._check(challenge_id, member=member)
        with self.assertRaises(PhoneVerificationInvalid):
            self._consume(challenge_id, member=None)
        self.assertEqual(self._consume(challenge_id, member=member).member_id, member.pk)
