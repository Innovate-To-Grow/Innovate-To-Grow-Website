"""Account step-up codes (email and SMS) and the grants they unlock."""

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.authn.models import AccountStepUpGrant, ContactEmail, ContactPhone, EmailAuthChallenge
from apps.authn.models import PhoneVerificationChallenge as PhoneChallenge
from apps.authn.services import AuthChallengeInvalid, PhoneVerificationInvalid, revoke_member_sessions
from apps.authn.services.account import (
    StepUpContactError,
    StepUpRequired,
    check_step_up_grant,
    request_step_up_code,
    resolve_step_up_target,
    trusted_step_up_targets,
    verify_step_up_code,
)
from apps.authn.services.account.step_up import hash_grant_secret
from apps.authn.tests.helpers import create_test_member
from apps.authn.tests.helpers.sms_provider import SMS_CODE, WRONG_CODE, patch_sms_provider

SEND = "apps.authn.services.email.send_email.send_verification_email"
CODE = "246810"
SESSION = "current-login"


class StepUpServiceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.member = create_test_member("owner@example.com")
        self.email = ContactEmail.objects.get(member=self.member)
        self.phone = ContactPhone.objects.create(member=self.member, phone_number="2095550123", verified=True)
        patcher = patch("apps.authn.services.email.challenges._random_code", return_value=CODE)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _request_email(self):
        with patch(SEND) as send:
            sent = request_step_up_code(member=self.member, contact_kind="email", contact_id=self.email.pk)
        send.assert_called_once()
        self.assertEqual(send.call_args.kwargs["purpose"], "account_update")
        return sent

    def _verify(self, sent, *, kind="email", contact=None, code=CODE):
        contact = contact or (self.email if kind == "email" else self.phone)
        return verify_step_up_code(
            member=self.member,
            session_id=SESSION,
            contact_kind=kind,
            contact_id=contact.pk,
            challenge_id=sent["challenge_id"],
            code=code,
        )

    def test_email_code_unlocks_one_grant_and_is_single_use(self):
        sent = self._request_email()
        self.assertEqual(sent["channel"], "email")
        self.assertEqual(sent["destination"], "o••••@example.com")
        self.assertNotIn(CODE, str(sent))
        challenge = EmailAuthChallenge.objects.get(pk=sent["challenge_id"])
        self.assertEqual(challenge.context_identifier, f"account_update:{self.member.pk}")

        secret, expires_at = self._verify(sent)
        grant = AccountStepUpGrant.objects.get(member=self.member)
        self.assertEqual(grant.secret_hash, hash_grant_secret(secret, session_id=SESSION))
        self.assertNotEqual(grant.secret_hash, secret)
        self.assertEqual(grant.channel, "email")
        self.assertAlmostEqual(expires_at, timezone.now() + timedelta(minutes=10), delta=timedelta(seconds=30))
        self.assertEqual(check_step_up_grant(self.member, secret, session_id=SESSION).pk, grant.pk)

        with self.assertRaises(AuthChallengeInvalid):
            self._verify(sent)
        self.assertEqual(AccountStepUpGrant.objects.count(), 1)

    def test_wrong_or_expired_email_code_creates_no_grant(self):
        sent = self._request_email()
        with self.assertRaises(AuthChallengeInvalid):
            self._verify(sent, code="000000")
        self.assertEqual(EmailAuthChallenge.objects.get(pk=sent["challenge_id"]).attempts, 1)
        EmailAuthChallenge.objects.filter(pk=sent["challenge_id"]).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        with self.assertRaises(AuthChallengeInvalid):
            self._verify(sent)
        self.assertFalse(AccountStepUpGrant.objects.exists())

    def test_sms_code_unlocks_a_grant(self):
        publish = patch_sms_provider(self)
        sent = request_step_up_code(member=self.member, contact_kind="phone", contact_id=self.phone.pk)
        publish.assert_called_once()
        self.assertEqual(sent["channel"], "sms")
        self.assertEqual(sent["destination"], "(•••) •••-0123")
        row = PhoneChallenge.objects.get(pk=sent["challenge_id"])
        self.assertEqual((row.purpose, row.member_id), ("account_update", self.member.pk))

        with self.assertRaises(PhoneVerificationInvalid):
            self._verify(sent, kind="phone", code=WRONG_CODE)
        secret, _expires_at = self._verify(sent, kind="phone", code=SMS_CODE)
        self.assertEqual(check_step_up_grant(self.member, secret, session_id=SESSION).channel, "sms")
        with self.assertRaises(StepUpRequired):
            check_step_up_grant(self.member, secret, session_id="another-login")
        with self.assertRaises(PhoneVerificationInvalid):
            self._verify(sent, kind="phone", code=SMS_CODE)

    def test_a_code_for_another_purpose_never_unlocks_a_grant(self):
        with patch(SEND):
            from apps.authn.services.email.challenges import issue_email_challenge

            other = issue_email_challenge(
                member=self.member, purpose="password_change", target_email="owner@example.com"
            )
        with self.assertRaises(AuthChallengeInvalid):
            self._verify({"challenge_id": str(other.pk)})
        self.assertFalse(AccountStepUpGrant.objects.exists())

    def test_contact_must_be_the_members_own_verified_contact(self):
        stranger = create_test_member("stranger@example.com")
        unverified = ContactPhone.objects.create(member=self.member, phone_number="2095550199")
        for kind, contact_id in (
            ("email", ContactEmail.objects.get(member=stranger).pk),
            ("phone", unverified.pk),
            ("phone", self.email.pk),
        ):
            with self.subTest(kind=kind), self.assertRaises(StepUpContactError):
                request_step_up_code(member=self.member, contact_kind=kind, contact_id=contact_id)
        for member in (None, AnonymousUser()):
            with self.subTest(member=member), self.assertRaises(StepUpContactError):
                resolve_step_up_target(member, contact_kind="email", contact_id=self.email.pk)

    def test_trusted_targets_list_verified_contacts_only(self):
        ContactEmail.objects.create(member=self.member, email_address="pending@example.com", email_type="secondary")
        ContactEmail.objects.create(
            member=self.member, email_address="alt@example.com", email_type="other", verified=True
        )
        targets = trusted_step_up_targets(self.member)
        self.assertEqual([t.destination for t in targets], ["owner@example.com", "alt@example.com", "+12095550123"])
        self.assertEqual([t.kind for t in targets], ["email", "email", "phone"])

    def test_grant_check_refuses_other_members_expired_revoked_and_wrong_secrets(self):
        secret, _ = self._verify(self._request_email())
        stranger = create_test_member("stranger@example.com")
        bad = ((stranger, secret), (self.member, secret + "x"), (self.member, ""), (self.member, None), (None, secret))
        unusable = ((self.member, "\ud800"), (self.member, secret + "x" * 600), (self.member, 7))
        for member, value in (*bad, *unusable):
            with self.subTest(value=value), self.assertRaises(StepUpRequired):
                check_step_up_grant(member, value, session_id=SESSION)
        with self.assertRaises(StepUpRequired):
            check_step_up_grant(self.member, secret, session_id="")

        revoke_member_sessions(self.member)
        with self.assertRaises(StepUpRequired):
            check_step_up_grant(self.member, secret, session_id=SESSION)
        self.assertIsNotNone(AccountStepUpGrant.objects.get().revoked_at)

    def test_expired_grants_fail_and_are_pruned(self):
        secret, _ = self._verify(self._request_email())
        AccountStepUpGrant.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        with self.assertRaises(StepUpRequired):
            check_step_up_grant(self.member, secret, session_id=SESSION)
        EmailAuthChallenge.objects.all().delete()
        self._verify(self._request_email())
        self.assertEqual(AccountStepUpGrant.objects.count(), 1)
