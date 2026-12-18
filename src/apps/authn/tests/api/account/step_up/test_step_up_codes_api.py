"""POST /authn/profile/step-up/request-code/ and /verify-code/: a code to a verified contact, then a grant."""

from unittest.mock import patch

from django.core.cache import cache
from rest_framework.test import APIClient, APITestCase

from apps.authn.models import AccountStepUpGrant, ContactEmail, ContactPhone, EmailAuthChallenge
from apps.authn.tests.helpers import bearer_header, create_test_member
from apps.authn.tests.helpers.sms_provider import SMS_CODE, WRONG_CODE, patch_sms_provider

REQUEST = "/authn/profile/step-up/request-code/"
VERIFY = "/authn/profile/step-up/verify-code/"
SEND = "apps.authn.services.email.send_email.send_verification_email"
CODE = "135790"


class StepUpCodesApiTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.member = create_test_member("owner@example.com")
        self.email = ContactEmail.objects.get(member=self.member)
        self.phone = ContactPhone.objects.create(member=self.member, phone_number="2095550123", verified=True)
        self.client.credentials(HTTP_AUTHORIZATION=bearer_header(self.member))
        patcher = patch("apps.authn.services.email.challenges._random_code", return_value=CODE)
        patcher.start()
        self.addCleanup(patcher.stop)

    def request_code(self, kind="email", contact=None):
        contact = contact or (self.email if kind == "email" else self.phone)
        return self.client.post(REQUEST, {"contact_kind": kind, "contact_id": str(contact.pk)}, format="json")

    def verify(self, challenge_id, *, kind="email", code=CODE):
        contact = self.email if kind == "email" else self.phone
        body = {"contact_kind": kind, "contact_id": str(contact.pk), "challenge_id": challenge_id, "code": code}
        return self.client.post(VERIFY, body, format="json")

    def test_email_step_up_returns_a_masked_destination_and_then_a_grant(self):
        with patch(SEND) as send:
            response = self.request_code()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["channel"], "email")
        self.assertEqual(response.data["destination"], "o••••@example.com")
        self.assertEqual(response.data["detail"], "Verification code sent.")
        self.assertNotIn(CODE, str(response.data))
        self.assertNotIn("owner@example.com", str(response.data))
        self.assertEqual(send.call_args.kwargs["recipient"], "owner@example.com")

        verified = self.verify(response.data["challenge_id"])
        self.assertEqual(verified.status_code, 200, verified.data)
        self.assertEqual(verified["Cache-Control"], "no-store")
        self.assertEqual(set(verified.data), {"detail", "grant", "expires_at"})
        self.assertNotIn(CODE, str(verified.data))
        self.assertEqual(AccountStepUpGrant.objects.get().member_id, self.member.pk)

        replay = self.verify(response.data["challenge_id"])
        self.assertEqual(replay.status_code, 400)
        self.assertEqual(replay.data["code"], "verification_invalid")

    def test_sms_step_up(self):
        patch_sms_provider(self)
        response = self.request_code("phone")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual((response.data["channel"], response.data["destination"]), ("sms", "(•••) •••-0123"))

        wrong = self.verify(response.data["challenge_id"], kind="phone", code=WRONG_CODE)
        self.assertEqual((wrong.status_code, wrong.data["code"]), (400, "verification_invalid"))
        verified = self.verify(response.data["challenge_id"], kind="phone", code=SMS_CODE)
        self.assertEqual(verified.status_code, 200, verified.data)
        self.assertEqual(AccountStepUpGrant.objects.get().channel, "sms")

    def test_wrong_code_creates_no_grant(self):
        with patch(SEND):
            challenge_id = self.request_code().data["challenge_id"]
        response = self.verify(challenge_id, code="000000")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "verification_invalid")
        self.assertEqual(EmailAuthChallenge.objects.get(pk=challenge_id).attempts, 1)
        self.assertFalse(AccountStepUpGrant.objects.exists())

    def test_unverified_or_foreign_contacts_are_refused_before_any_send(self):
        unverified = ContactEmail.objects.create(
            member=self.member, email_address="pending@example.com", email_type="secondary"
        )
        foreign = ContactEmail.objects.get(member=create_test_member("other@example.com"))
        with patch(SEND) as send:
            for contact in (unverified, foreign):
                with self.subTest(contact=contact.email_address):
                    response = self.request_code(contact=contact)
                    self.assertEqual(response.status_code, 400, response.data)
                    self.assertEqual(response.data["code"], "step_up_contact_invalid")
                    self.assertNotIn(contact.email_address, str(response.data))
        send.assert_not_called()

    def test_sms_guesses_run_out_with_a_429_and_no_grant(self):
        patch_sms_provider(self)
        challenge_id = self.request_code("phone").data["challenge_id"]
        answers = [self.verify(challenge_id, kind="phone", code=WRONG_CODE) for _ in range(5)]
        self.assertEqual([answer.status_code for answer in answers], [400, 400, 400, 400, 429])
        self.assertEqual(self.verify(challenge_id, kind="phone", code=SMS_CODE).status_code, 400)
        self.assertFalse(AccountStepUpGrant.objects.exists())

    def test_a_contact_unverified_after_the_send_unlocks_nothing(self):
        with patch(SEND):
            challenge_id = self.request_code().data["challenge_id"]
        ContactEmail.objects.filter(pk=self.email.pk).update(verified=False)
        response = self.verify(challenge_id)
        self.assertEqual((response.status_code, response.data["code"]), (400, "step_up_contact_invalid"))
        self.assertFalse(AccountStepUpGrant.objects.exists())

    def test_another_members_code_never_unlocks_a_grant(self):
        other = create_test_member("other@example.com")
        other_client = APIClient()
        other_client.credentials(HTTP_AUTHORIZATION=bearer_header(other))
        body = {"contact_kind": "email", "contact_id": str(ContactEmail.objects.get(member=other).pk)}
        with patch(SEND):
            other_challenge = other_client.post(REQUEST, body, format="json").data["challenge_id"]
        response = self.verify(other_challenge)
        self.assertEqual((response.status_code, response.data["code"]), (400, "verification_invalid"))
        own = other_client.post(VERIFY, {**body, "challenge_id": other_challenge, "code": CODE}, format="json")
        self.assertEqual(own.status_code, 200, own.data)  # the code itself was good: only the caller was wrong
        self.assertEqual(AccountStepUpGrant.objects.get().member_id, other.pk)

    def test_a_contact_lost_during_the_send_answers_the_same_400(self):
        from apps.authn.services.account import StepUpContactError

        failing = patch("apps.authn.views.account.step_up.request_step_up_code", side_effect=StepUpContactError("gone"))
        with failing, patch(SEND) as send:
            response = self.request_code()
        self.assertEqual((response.status_code, response.data["code"]), (400, "step_up_contact_invalid"))
        send.assert_not_called()

    def test_non_us_phones_are_not_step_up_channels(self):
        canadian = ContactPhone.objects.create(
            member=self.member, phone_number="4165550123", region="1-CA", verified=True
        )
        response = self.request_code("phone", contact=canadian)
        self.assertEqual((response.status_code, response.data["code"]), (400, "step_up_contact_invalid"))

    def test_malformed_bodies_are_400(self):
        for body in ({}, {"contact_kind": "fax", "contact_id": str(self.email.pk)}, {"contact_kind": "email"}):
            with self.subTest(body=body):
                self.assertEqual(self.client.post(REQUEST, body, format="json").status_code, 400)
        response = self.client.post(VERIFY, {"contact_kind": "email", "contact_id": str(self.email.pk)}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("code", response.data)

    def test_signed_out_callers_are_refused(self):
        anonymous = APIClient()
        self.assertEqual(anonymous.post(REQUEST, {}, format="json").status_code, 401)
        self.assertEqual(anonymous.post(VERIFY, {}, format="json").status_code, 401)
