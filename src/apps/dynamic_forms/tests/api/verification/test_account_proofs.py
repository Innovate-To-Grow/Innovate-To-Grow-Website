"""Linked contact questions that require a new form proof in addition to account verification."""

import json

from apps.authn.models import ContactEmail, ContactPhone, EmailAuthChallenge, PhoneVerificationChallenge
from apps.authn.tests.helpers.sms_provider import SMS_CODE, patch_sms_provider
from apps.dynamic_forms.models import DynamicFormResponse
from apps.dynamic_forms.tests.api.support import FormApiTestCase, account_question
from apps.dynamic_forms.tests.helpers import make_member

FRESH = {"mode": "required", "accept_account_verified": False}
EDITING = {"allow_response_editing": True, "edit_window_hours": 24, "allow_save_resume": True}


class AccountProofTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        self.member = make_member(email="kim@example.com")
        self.email = ContactEmail.objects.get(member=self.member)
        self.client.force_authenticate(self.member)
        self.provider = patch_sms_provider(self)

    def linked_form(self, kind="email", *, required=True):
        item = account_question("q_link", kind, "Contact", required=required, verification=FRESH)
        self.form, self.version = self.publish([item], access_mode="login_required", settings=EDITING)

    def proof(self, contact, **kwargs):
        destination = contact.email_address if isinstance(contact, ContactEmail) else contact.phone_number
        answer = self.verified_answer(self.form, self.version, "q_link", destination, **kwargs)
        del answer["value"]
        return {"contact_id": str(contact.pk), **answer}

    def submit_choice(self, answer):
        return self.submit(self.form, self.version, {"q_link": answer})

    def assert_needs_proof(self, response):
        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(response.data["code"], "verification_required")
        self.assertIn("q_link", response.data["field_errors"])

    def test_only_owned_verified_destinations_can_receive_or_verify_a_code(self):
        self.linked_form()
        make_member(email="stranger@example.com")
        ContactEmail.objects.create(member=self.member, email_address="pending@example.com", email_type="other")
        for address in ("pending@example.com", "stranger@example.com"):
            with self.subTest(address=address):
                refused = self.send_code(self.form, self.version, "q_link", address)
                self.assertEqual((refused.status_code, refused.data["code"]), (400, "invalid_destination"))
                self.sent_email.assert_not_called()
        sent = self.send_code(self.form, self.version, "q_link", "KIM@example.com")
        self.assertEqual(sent.status_code, 200, sent.data)
        ContactEmail.objects.filter(pk=self.email.pk).update(verified=False)
        checked = self.check_code(self.form, self.version, "q_link", "kim@example.com", sent.data["challenge_id"])
        self.assertEqual(checked.data["code"], "invalid_destination")

    def test_email_proof_is_bound_to_the_selected_contact_and_consumed_once(self):
        self.linked_form()
        other = ContactEmail.objects.create(
            member=self.member, email_address="other@example.com", email_type="other", verified=True
        )
        self.assert_needs_proof(self.submit_choice({"contact_id": str(self.email.pk)}))
        answer = self.proof(self.email)
        self.assert_needs_proof(self.submit_choice({**answer, "contact_id": str(other.pk)}))
        self.assert_needs_proof(self.submit_choice({**answer, "verification_token": ""}))
        for extra in ({"verified": True}, {"challenge_id": 123}, {"value": "forged@example.com"}):
            self.assertEqual(self.submit_choice({**answer, **extra}).data["code"], "invalid_answers")
        created = self.submit_choice(answer)
        self.assertEqual(created.status_code, 201, created.data)
        self.assert_needs_proof(self.submit_choice(answer))
        challenge = EmailAuthChallenge.objects.get(pk=answer["challenge_id"])
        self.assertEqual(challenge.status, EmailAuthChallenge.Status.CONSUMED)
        document = DynamicFormResponse.objects.get().answers
        entry = document["items"][0]
        self.assertEqual((entry["value"], entry["verification"]), ("kim@example.com", "form_code"))
        for secret in answer.values():
            self.assertNotIn(secret, json.dumps(document))

    def test_phone_needs_both_account_verification_and_a_fresh_sms(self):
        self.linked_form("phone")
        phone = ContactPhone.objects.create(member=self.member, phone_number="2095550100", verified=False)
        refused = self.send_code(self.form, self.version, "q_link", "+12095550100")
        self.assertEqual(refused.data["code"], "invalid_destination")
        self.provider.assert_not_called()
        phone.verified = True
        phone.save()
        self.assert_needs_proof(self.submit_choice({"contact_id": str(phone.pk)}))
        answer = self.proof(phone, code=SMS_CODE)
        ContactPhone.objects.filter(pk=phone.pk).update(verified=False)
        self.assert_needs_proof(self.submit_choice(answer))
        ContactPhone.objects.filter(pk=phone.pk).update(verified=True)
        created = self.submit_choice(answer)
        self.assertEqual(created.status_code, 201, created.data)
        challenge = PhoneVerificationChallenge.objects.get(pk=answer["challenge_id"])
        self.assertEqual((challenge.phone_number, challenge.status), ("+12095550100", "consumed"))
        entry = DynamicFormResponse.objects.get().answers["items"][0]
        self.assertEqual((entry["value"], entry["verification"]), ("2095550100", "form_code"))

    def test_optional_contact_can_be_blank(self):
        self.linked_form(required=False)
        self.assert_needs_proof(self.submit_choice({"contact_id": str(self.email.pk)}))
        self.assertEqual(self.submit_choice({"contact_id": None}).status_code, 201)

    def test_drafts_and_edits_restore_only_the_selection_and_edits_require_a_new_code(self):
        self.linked_form()
        answer = self.proof(self.email)
        body = {"version_id": str(self.version.pk), "answers": {"q_link": answer}}
        selection = {"q_link": {"contact_id": str(self.email.pk)}}
        saved = self.client.put(self.url(self.form, "draft/"), body, format="json")
        self.assertEqual(saved.data["answers"], selection)
        created = self.submit_choice(answer)
        url = self.url(self.form, f"responses/{created.data['id']}/")
        self.assertEqual(self.client.get(url).data["answers"], selection)
        self.assert_needs_proof(self.client.put(url, {**body, "answers": selection}, format="json"))
        self.assert_needs_proof(self.client.put(url, body, format="json"))
        body["answers"]["q_link"] = self.proof(self.email)
        self.assertEqual(self.client.put(url, body, format="json").status_code, 200)
