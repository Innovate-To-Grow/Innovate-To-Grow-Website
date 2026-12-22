"""Account-linked answers are read from the CURRENT account at submit time; submitting never writes the account."""

import json
import uuid

from apps.authn.models import ContactEmail, ContactPhone
from apps.dynamic_forms.models import DynamicFormResponse
from apps.dynamic_forms.tests.api.support import FormApiTestCase, account_question
from apps.dynamic_forms.tests.helpers import make_member

ITEMS = [
    account_question("q_name", "full_name", "Name", required=True),
    account_question("q_org", "organization", "Organization"),
    account_question("q_email", "email", "Email", required=True),
    account_question("q_phone", "phone", "Phone"),
]


class AccountFieldTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = self.publish(ITEMS, access_mode="login_required")
        self.member = make_member(email="alex@ucmerced.edu", first_name="Alex", last_name="Example", organization="UCM")
        self.email = ContactEmail.objects.get(member=self.member)
        self.client.force_authenticate(self.member)

    def answers(self, **overrides):
        answers = {
            "q_name": {"expected": {"first": "Alex", "middle": "", "last": "Example"}},
            "q_org": {"expected": "UCM"},
            "q_email": {"contact_id": str(self.email.pk)},
            "q_phone": {"contact_id": None},
        }
        answers.update(overrides)
        return answers

    def entries(self, response):
        stored = DynamicFormResponse.objects.get(pk=response.data["id"])
        return {entry["id"]: entry for entry in stored.answers["items"]}, stored

    def test_the_snapshot_holds_current_account_values_and_no_contact_ids(self):
        response = self.submit(self.form, self.version, self.answers())
        self.assertEqual(response.status_code, 201, response.data)
        entries, stored = self.entries(response)
        self.assertEqual(entries["q_name"]["value"], {"first": "Alex", "middle": "", "last": "Example"})
        self.assertEqual(entries["q_name"]["source"], "member_profile")
        self.assertEqual(entries["q_org"]["value"], "UCM")
        self.assertEqual(entries["q_email"]["value"], "alex@ucmerced.edu")
        self.assertEqual(
            (entries["q_email"]["verified"], entries["q_email"]["verification"]), (True, "account_contact")
        )
        self.assertIsNone(entries["q_phone"]["value"])
        self.assertNotIn(str(self.email.pk), json.dumps(stored.answers))
        self.assertEqual(stored.respondent_label, "Alex Example")

    def test_a_changed_account_value_is_account_value_changed(self):
        response = self.submit(self.form, self.version, self.answers(q_org={"expected": "Old Org"}))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "account_value_changed")
        self.assertEqual(list(response.data["field_errors"]), ["q_org"])
        name = self.answers(q_name={"expected": {"first": "Alexander", "last": "Example"}})
        self.assertEqual(self.submit(self.form, self.version, name).data["code"], "account_value_changed")

    def test_selecting_a_contact_never_changes_the_account(self):
        other = ContactEmail.objects.create(
            member=self.member, email_address="alex@example.com", email_type="secondary", verified=False
        )
        phone = ContactPhone.objects.create(member=self.member, phone_number="2095550100", verified=True)
        before = list(ContactEmail.objects.values_list("pk", "email_type", "verified", "subscribe"))
        response = self.submit(
            self.form,
            self.version,
            self.answers(q_email={"contact_id": str(other.pk)}, q_phone={"contact_id": str(phone.pk)}),
        )
        self.assertEqual(response.status_code, 201, response.data)
        entries, _stored = self.entries(response)
        self.assertEqual((entries["q_email"]["value"], entries["q_email"]["verified"]), ("alex@example.com", False))
        self.assertEqual(entries["q_phone"]["value"], "2095550100")
        self.assertEqual(entries["q_phone"]["display"], "(209) 555-0100")
        self.assertEqual(list(ContactEmail.objects.values_list("pk", "email_type", "verified", "subscribe")), before)
        self.member.refresh_from_db()
        self.assertEqual((self.member.first_name, self.member.organization), ("Alex", "UCM"))

    def test_forged_and_malformed_contact_ids_are_refused(self):
        stranger = make_member(email="stranger@example.com")
        foreign = ContactEmail.objects.get(member=stranger)
        cases = (
            {"contact_id": str(foreign.pk)},
            {"contact_id": str(uuid.uuid4())},
            {"contact_id": "not-a-uuid"},
            {"contact_id": str(self.email.pk), "verified": True},
            "alex@ucmerced.edu",
        )
        for answer in cases:
            with self.subTest(answer=answer):
                response = self.submit(self.form, self.version, self.answers(q_email=answer))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data["code"], "invalid_answers")
                self.assertIn("q_email", response.data["field_errors"])
        self.assertFalse(DynamicFormResponse.objects.exists())

    def test_required_account_contact_must_be_chosen(self):
        response = self.submit(self.form, self.version, self.answers(q_email={"contact_id": None}))
        self.assertEqual(response.data["field_errors"], {"q_email": ["This question is required."]})

    def test_malformed_expected_values_are_invalid(self):
        for answer in ("UCM", {"expected": 5}, {"expected": "UCM", "value": "x"}):
            with self.subTest(answer=answer):
                response = self.submit(self.form, self.version, self.answers(q_org=answer))
                self.assertEqual(response.data["code"], "invalid_answers")
        response = self.submit(self.form, self.version, self.answers(q_name={"expected": {"nick": "Al"}}))
        self.assertEqual(response.data["code"], "invalid_answers")


class VerifiedAccountContactTests(FormApiTestCase):
    def test_a_verification_required_account_contact_must_be_verified_on_the_account(self):
        verification = {"mode": "required", "accept_account_verified": True}
        items = [account_question("q_phone", "phone", "Phone", verification=verification)]
        form, version = self.publish(items, access_mode="login_required")
        member = make_member(email="v@example.com")
        phone = ContactPhone.objects.create(member=member, phone_number="2095550100", verified=False)
        self.client.force_authenticate(member)
        response = self.submit(form, version, {"q_phone": {"contact_id": str(phone.pk)}})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "verification_required")
        phone.verified = True
        phone.save()
        response = self.submit(form, version, {"q_phone": {"contact_id": str(phone.pk)}})
        self.assertEqual(response.status_code, 201)

    def test_middle_name_hidden_by_the_question_is_not_compared(self):
        items = [account_question("q_name", "full_name", "Name", config={"show_middle": False})]
        form, version = self.publish(items, access_mode="login_required")
        member = make_member(email="n@example.com", first_name="Ana", middle_name="Q", last_name="Lim")
        self.client.force_authenticate(member)
        response = self.submit(form, version, {"q_name": {"expected": {"first": "Ana", "last": "Lim"}}})
        self.assertEqual(response.status_code, 201, response.data)
        stored = DynamicFormResponse.objects.get(pk=response.data["id"])
        self.assertEqual(stored.answers["items"][0]["value"], {"first": "Ana", "middle": "", "last": "Lim"})

    def test_an_empty_account_value_is_unanswered(self):
        items = [account_question("q_org", "organization", "Organization", required=True)]
        form, version = self.publish(items, access_mode="login_required")
        self.client.force_authenticate(make_member(email="e@example.com"))
        response = self.submit(form, version, {"q_org": {"expected": ""}})
        self.assertEqual(response.data["field_errors"], {"q_org": ["This question is required."]})
        self.assertEqual(self.submit(form, version, {"q_org": None}).data["code"], "invalid_answers")
