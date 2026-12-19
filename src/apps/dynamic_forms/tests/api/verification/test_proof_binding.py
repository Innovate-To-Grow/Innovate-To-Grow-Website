"""A form proof is bound to (form, version, question, respondent, destination): every mismatch is refused."""

from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APIClient

from apps.authn.models import EmailAuthChallenge
from apps.dynamic_forms.models import DynamicFormResponse
from apps.dynamic_forms.tests.api.support import FormApiTestCase, email_question
from apps.dynamic_forms.tests.helpers import make_member, publish_form, question

ITEMS = [question(), email_question(required=True), email_question("q_email2")]


class ProofBindingTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = self.publish(ITEMS)

    def refused(self, answers, *, form=None, version=None, client=None):
        response = self.submit(form or self.form, version or self.version, answers, client=client)
        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(response.data["code"], "verification_required")
        return response

    def test_a_proof_for_another_question_is_refused(self):
        answer = self.verified_answer(self.form, self.version, "q_email2", "guest@example.com")
        self.refused({"q_title": "x", "q_email": answer})

    def test_a_proof_for_another_destination_is_refused(self):
        answer = self.verified_answer(self.form, self.version, "q_email", "guest@example.com")
        self.refused({"q_title": "x", "q_email": {**answer, "value": "other@example.com"}})

    def test_a_proof_from_another_browser_session_is_refused(self):
        answer = self.verified_answer(self.form, self.version, "q_email", "guest@example.com")
        self.refused({"q_title": "x", "q_email": answer}, client=APIClient())

    def test_a_proof_for_another_form_is_refused(self):
        other_form, other_version = self.publish(ITEMS)
        answer = self.verified_answer(other_form, other_version, "q_email", "guest@example.com")
        self.refused({"q_title": "x", "q_email": answer})

    def test_a_proof_for_an_older_version_is_refused(self):
        answer = self.verified_answer(self.form, self.version, "q_email", "guest@example.com")
        self.form.draft_schema = {"items": [*ITEMS, question("q_more", label="More")]}
        self.form.save()
        newer = publish_form(self.form)
        self.refused({"q_title": "x", "q_email": answer}, version=newer)

    def test_a_member_proof_does_not_work_for_a_guest_and_back(self):
        member_client = APIClient()
        member_client.force_authenticate(make_member(email="m@example.com"))
        answer = self.verified_answer(self.form, self.version, "q_email", "guest@example.com", client=member_client)
        member_client.force_authenticate(None)
        self.refused({"q_title": "x", "q_email": answer}, client=member_client)

    def test_an_expired_proof_is_refused(self):
        answer = self.verified_answer(self.form, self.version, "q_email", "guest@example.com")
        EmailAuthChallenge.objects.filter(pk=answer["challenge_id"]).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        self.refused({"q_title": "x", "q_email": answer})

    def test_a_forged_token_or_challenge_is_refused(self):
        answer = self.verified_answer(self.form, self.version, "q_email", "guest@example.com")
        self.refused({"q_title": "x", "q_email": {**answer, "verification_token": "forged"}})
        self.refused({"q_title": "x", "q_email": {**answer, "challenge_id": "not-a-uuid"}})
        self.assertEqual(self.submit(self.form, self.version, {"q_title": "x", "q_email": answer}).status_code, 201)
        self.assertEqual(DynamicFormResponse.objects.count(), 1)


class AccountVerifiedTests(FormApiTestCase):
    def test_a_members_verified_account_email_satisfies_verification(self):
        form, version = self.publish([email_question(required=True)])
        self.client.force_authenticate(make_member(email="kim@example.com"))
        response = self.submit(form, version, {"q_email": "KIM@example.com"})
        self.assertEqual(response.status_code, 201, response.data)
        entry = DynamicFormResponse.objects.get().answers["items"][0]
        self.assertEqual((entry["value"], entry["verification"]), ("kim@example.com", "account_contact"))

    def test_a_fresh_code_is_needed_when_account_contacts_are_not_accepted(self):
        form, version = self.publish([email_question(required=True, accept_account=False)])
        self.client.force_authenticate(make_member(email="kim@example.com"))
        self.assertEqual(self.submit(form, version, {"q_email": "kim@example.com"}).status_code, 409)
        answer = self.verified_answer(form, version, "q_email", "kim@example.com")
        response = self.submit(form, version, {"q_email": answer})
        self.assertEqual(response.status_code, 201, response.data)
        entry = DynamicFormResponse.objects.get().answers["items"][0]
        self.assertEqual(entry["verification"], "form_code")
