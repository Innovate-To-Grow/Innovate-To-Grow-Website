"""Form-scoped SMS codes for typed-in phone answers (the real SMS service with only the provider mocked)."""

from apps.authn.models import ContactPhone, PhoneVerificationChallenge
from apps.authn.tests.helpers.sms_provider import SMS_CODE, WRONG_CODE, patch_sms_provider, sms_budget_used
from apps.dynamic_forms.models import DynamicFormResponse
from apps.dynamic_forms.tests.api.support import FormApiTestCase, phone_question
from apps.dynamic_forms.tests.helpers import question


class PhoneVerificationTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        self.provider = patch_sms_provider(self)
        self.form, self.version = self.publish([question(required=True), phone_question(required=True)])

    def test_a_guest_verifies_a_phone_and_submits(self):
        answer = self.verified_answer(self.form, self.version, "q_phone", "(209) 555-0100", code=SMS_CODE)
        self.assertEqual(set(answer), {"value", "challenge_id"})
        self.assertEqual(self.provider.call_count, 1)
        self.assertEqual(sms_budget_used(), 1)
        challenge = PhoneVerificationChallenge.objects.get(pk=answer["challenge_id"])
        self.assertIsNone(challenge.member)
        self.assertEqual((challenge.phone_number, challenge.status), ("+12095550100", "verified"))

        response = self.submit(self.form, self.version, {"q_title": "x", "q_phone": {**answer, "value": "2095550100"}})

        self.assertEqual(response.status_code, 201, response.data)
        entry = DynamicFormResponse.objects.get().answers["items"][1]
        self.assertEqual((entry["value"], entry["verification"]), ("2095550100", "form_code"))
        challenge.refresh_from_db()
        self.assertEqual(challenge.status, "consumed")
        self.assertFalse(ContactPhone.objects.exists())

    def test_a_wrong_code_is_refused_without_echoing_it(self):
        sent = self.send_code(self.form, self.version, "q_phone", "2095550100")
        checked = self.check_code(
            self.form, self.version, "q_phone", "2095550100", sent.data["challenge_id"], code=WRONG_CODE
        )
        self.assertEqual(checked.status_code, 400)
        self.assertEqual(checked.data["code"], "verification_invalid")
        self.assertNotIn(WRONG_CODE, str(checked.data))

    def test_a_new_code_for_the_same_number_supersedes_the_old_proof(self):
        first = self.verified_answer(self.form, self.version, "q_phone", "2095550100", code=SMS_CODE)
        self.verified_answer(self.form, self.version, "q_phone", "2095550100", code=SMS_CODE)
        response = self.submit(self.form, self.version, {"q_title": "x", "q_phone": first})
        self.assertEqual(response.data["code"], "verification_required")

    def test_non_us_numbers_get_no_code(self):
        response = self.send_code(self.form, self.version, "q_phone", "+44 20 7946 0958")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "invalid_destination")
        self.assertEqual(list(response.data["field_errors"]), ["q_phone"])
        self.assertEqual(self.provider.call_count, 0)
