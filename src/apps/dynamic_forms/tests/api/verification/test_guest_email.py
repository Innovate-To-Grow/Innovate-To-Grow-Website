"""Acceptance scenario 2 (server side): a guest verifies an email address for a form without signing up."""

import json

from apps.authn.models import ContactEmail, EmailAuthChallenge, Member
from apps.dynamic_forms.models import DynamicFormResponse
from apps.dynamic_forms.tests.api.support import EMAIL_CODE, FormApiTestCase, email_question, phone_question
from apps.dynamic_forms.tests.helpers import question

ITEMS = [question(required=True), email_question(required=True), phone_question()]


class GuestEmailTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = self.publish(ITEMS)

    def test_a_guest_submits_a_verified_email_and_no_account_is_created(self):
        members, contacts = Member.objects.count(), ContactEmail.objects.count()
        sent = self.send_code(self.form, self.version, "q_email", " Guest@Example.COM ")
        self.assertEqual(sent.status_code, 200, sent.data)
        self.assertEqual(set(sent.data), {"detail", "challenge_id"})
        self.assertNotIn(EMAIL_CODE, json.dumps(sent.data))
        self.assertEqual(self.sent_email.call_count, 1)
        challenge = EmailAuthChallenge.objects.get(pk=sent.data["challenge_id"])
        self.assertIsNone(challenge.member)
        self.assertEqual((challenge.purpose, challenge.target_email), ("dynamic_form", "guest@example.com"))
        self.assertTrue(challenge.context_identifier.startswith("dynamic-form:"))

        checked = self.check_code(self.form, self.version, "q_email", "guest@example.com", sent.data["challenge_id"])
        self.assertEqual(checked.status_code, 200, checked.data)
        self.assertTrue(checked.data["verified"])
        self.assertEqual(checked["Cache-Control"], "private, no-store")
        answer = {
            "value": "guest@example.com",
            "challenge_id": checked.data["challenge_id"],
            "verification_token": checked.data["verification_token"],
        }

        response = self.submit(self.form, self.version, {"q_title": "Bikes", "q_email": answer, "q_phone": None})

        self.assertEqual(response.status_code, 201, response.data)
        stored = DynamicFormResponse.objects.get(pk=response.data["id"])
        entry = next(entry for entry in stored.answers["items"] if entry["id"] == "q_email")
        self.assertEqual(entry["value"], "guest@example.com")
        self.assertEqual((entry["verified"], entry["verification"]), (True, "form_code"))
        phone = next(entry for entry in stored.answers["items"] if entry["id"] == "q_phone")
        self.assertEqual((phone["value"], phone["verified"]), (None, False))
        text = json.dumps(stored.answers)
        for secret in (answer["challenge_id"], answer["verification_token"], EMAIL_CODE):
            self.assertNotIn(secret, text)
        self.assertEqual((Member.objects.count(), ContactEmail.objects.count()), (members, contacts))
        challenge.refresh_from_db()
        self.assertEqual(challenge.status, EmailAuthChallenge.Status.CONSUMED)

    def test_a_supplied_unverified_value_is_refused_without_losing_other_answers(self):
        response = self.submit(
            self.form, self.version, {"q_title": "Bikes", "q_email": "guest@example.com", "q_phone": "2095550100"}
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "verification_required")
        self.assertEqual(set(response.data["field_errors"]), {"q_email", "q_phone"})
        self.assertFalse(DynamicFormResponse.objects.exists())

    def test_a_proof_is_single_use(self):
        answer = self.verified_answer(self.form, self.version, "q_email", "guest@example.com")
        first = self.submit(self.form, self.version, {"q_title": "One", "q_email": answer})
        again = self.submit(self.form, self.version, {"q_title": "Two", "q_email": answer})
        self.assertEqual(first.status_code, 201)
        self.assertEqual(again.status_code, 409)
        self.assertEqual(again.data["code"], "verification_required")
        self.assertIn("q_email", again.data["field_errors"])

    def test_a_refused_submission_keeps_the_proof_usable(self):
        answer = self.verified_answer(self.form, self.version, "q_email", "guest@example.com")
        refused = self.submit(self.form, self.version, {"q_email": answer})  # q_title is required
        self.assertEqual(refused.status_code, 400)
        accepted = self.submit(self.form, self.version, {"q_title": "Bikes", "q_email": answer})
        self.assertEqual(accepted.status_code, 201, accepted.data)

    def test_an_email_answer_without_its_token_needs_verification(self):
        answer = self.verified_answer(self.form, self.version, "q_email", "guest@example.com")
        answer.pop("verification_token")
        response = self.submit(self.form, self.version, {"q_title": "Bikes", "q_email": answer})
        self.assertEqual(response.data["code"], "verification_required")

    def test_malformed_answer_objects_are_invalid(self):
        for answer in (
            {"value": "guest@example.com", "challenge_id": 5},
            {"value": "guest@example.com", "challenge_id": "x" * 600},
            {"value": "guest@example.com", "verified": True},
        ):
            with self.subTest(answer=answer):
                response = self.submit(self.form, self.version, {"q_title": "Bikes", "q_email": answer})
                self.assertEqual(response.data["code"], "invalid_answers")

    def test_optional_verified_fields_may_stay_blank(self):
        response = self.submit(self.form, self.version, {"q_title": "Bikes", "q_email": None})
        self.assertEqual(response.data["field_errors"], {"q_email": ["This question is required."]})
        form, version = self.publish([question(), email_question(required=False)])
        self.assertEqual(self.submit(form, version, {"q_title": "Bikes", "q_email": {"value": ""}}).status_code, 201)
