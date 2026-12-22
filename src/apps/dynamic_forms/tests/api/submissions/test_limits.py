"""Submission limits hold across every placement of a form: one per account, per verified email, per verified phone."""

import hashlib

from rest_framework.test import APIClient

from apps.authn.models import EmailAuthChallenge, PhoneVerificationChallenge
from apps.authn.tests.helpers.sms_provider import SMS_CODE, patch_sms_provider
from apps.dynamic_forms.models import DynamicFormResponse
from apps.dynamic_forms.tests.api.support import FormApiTestCase, email_question, phone_question
from apps.dynamic_forms.tests.helpers import make_member, make_page, place_form, question

PAGE_A = {"kind": "page", "route": "/apply", "sort_order": 0}
PAGE_B = {"kind": "page", "route": "/partners", "sort_order": 1}


class LimitTests(FormApiTestCase):
    def place_twice(self, form):
        place_form(form, make_page(route="/apply"), sort_order=0)
        place_form(form, make_page(route="/partners"), sort_order=1)

    def test_one_per_account_across_two_placements(self):
        settings = {"submission_limit": {"mode": "one_per_account", "field_id": None}}
        form, version = self.publish([question()], access_mode="login_required", settings=settings)
        self.place_twice(form)
        member = make_member(email="kim@example.com")
        self.client.force_authenticate(member)
        first = self.submit(form, version, {"q_title": "A"}, source=PAGE_A)
        second = self.submit(form, version, {"q_title": "B"}, source=PAGE_B)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 409)
        self.assertEqual(second.data["code"], "already_submitted")
        self.assertEqual(second.data["response_id"], first.data["id"])
        self.assertEqual(DynamicFormResponse.objects.get().limit_key, f"member:{member.pk}")
        other = APIClient()
        other.force_authenticate(make_member(email="lee@example.com"))
        self.assertEqual(self.submit(form, version, {"q_title": "C"}, source=PAGE_B, client=other).status_code, 201)

    def test_one_per_email_refuses_a_second_respondent_and_keeps_their_proof(self):
        settings = {"submission_limit": {"mode": "one_per_email", "field_id": "q_email"}}
        form, version = self.publish([question(), email_question(required=True)], settings=settings)
        self.place_twice(form)
        first = self.verified_answer(form, version, "q_email", "Team@Example.com")
        self.assertEqual(self.submit(form, version, {"q_email": first}, source=PAGE_A).status_code, 201)
        stored = DynamicFormResponse.objects.get()
        self.assertEqual(stored.limit_key, "email:" + hashlib.sha256(b"team@example.com").hexdigest())

        other = APIClient()
        second = self.verified_answer(form, version, "q_email", "team@example.com", client=other)
        response = self.submit(form, version, {"q_email": second}, source=PAGE_B, client=other)

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "already_submitted")
        self.assertNotIn("response_id", response.data)
        challenge = EmailAuthChallenge.objects.get(pk=second["challenge_id"])
        self.assertEqual(challenge.status, EmailAuthChallenge.Status.VERIFIED)

    def test_an_unverified_email_never_reveals_whether_it_already_responded(self):
        settings = {"submission_limit": {"mode": "one_per_email", "field_id": "q_email"}}
        form, version = self.publish([email_question(required=True)], settings=settings)
        answer = self.verified_answer(form, version, "q_email", "team@example.com")
        self.submit(form, version, {"q_email": answer})
        forged = {"value": "team@example.com", "challenge_id": answer["challenge_id"], "verification_token": "x"}
        response = self.submit(form, version, {"q_email": forged}, client=APIClient())
        self.assertEqual(response.data["code"], "verification_required")

    def test_one_per_phone_uses_the_e164_number(self):
        patch_sms_provider(self)
        settings = {"submission_limit": {"mode": "one_per_phone", "field_id": "q_phone"}}
        form, version = self.publish([phone_question(required=True)], settings=settings)
        first = self.verified_answer(form, version, "q_phone", "209-555-0100", code=SMS_CODE)
        self.assertEqual(self.submit(form, version, {"q_phone": first}).status_code, 201)
        self.assertEqual(
            DynamicFormResponse.objects.get().limit_key, "phone:" + hashlib.sha256(b"+12095550100").hexdigest()
        )
        other = APIClient()
        second = self.verified_answer(form, version, "q_phone", "+1 209 555 0100", code=SMS_CODE, client=other)
        response = self.submit(form, version, {"q_phone": second}, client=other)
        self.assertEqual(response.data["code"], "already_submitted")
        self.assertEqual(PhoneVerificationChallenge.objects.get(pk=second["challenge_id"]).status, "verified")

    def test_multiple_responses_need_no_limit_key(self):
        form, version = self.publish([question()])
        self.submit(form, version, {"q_title": "A"})
        self.submit(form, version, {"q_title": "A"})
        self.assertEqual(list(DynamicFormResponse.objects.values_list("limit_key", flat=True)), [None, None])
