"""Reading an own response back with account-linked phone answers and unanswered questions."""

from apps.authn.models import ContactPhone
from apps.dynamic_forms.models import DynamicFormResponse
from apps.dynamic_forms.tests.api.support import FormApiTestCase, account_question, phone_question
from apps.dynamic_forms.tests.helpers import make_member, question

EDITING = {"allow_response_editing": True, "edit_window_hours": 24}


class AccountPhoneTests(FormApiTestCase):
    def test_account_phones_come_back_as_contact_ids_and_blank_text_stays_blank(self):
        items = [
            question(required=True),
            question("q_note", label="Note"),
            account_question("q_phone", "phone", "Phone"),
        ]
        form, version = self.publish(items, access_mode="login_required", settings=EDITING)
        member = make_member(email="kim@example.com")
        phone = ContactPhone.objects.create(member=member, phone_number="2095550100", verified=True)
        self.client.force_authenticate(member)
        created = self.submit(form, version, {"q_title": "Bikes", "q_phone": {"contact_id": str(phone.pk)}})
        self.assertEqual(created.status_code, 201, created.data)
        body = self.client.get(self.url(form, f"responses/{created.data['id']}/")).data
        self.assertEqual(
            body["answers"], {"q_title": "Bikes", "q_note": None, "q_phone": {"contact_id": str(phone.pk)}}
        )

    def test_a_typed_phone_matching_a_verified_account_phone_needs_no_code(self):
        form, version = self.publish([phone_question(required=True)])
        member = make_member(email="kim@example.com")
        ContactPhone.objects.create(member=member, phone_number="2095550100", verified=True)
        self.client.force_authenticate(member)
        response = self.submit(form, version, {"q_phone": "(209) 555-0100"})
        self.assertEqual(response.status_code, 201, response.data)
        entry = DynamicFormResponse.objects.get().answers["items"][0]
        self.assertEqual((entry["value"], entry["verification"]), ("2095550100", "account_contact"))
