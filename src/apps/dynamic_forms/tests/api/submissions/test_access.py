"""Login Required and Restricted forms: who may respond, and how member responses are linked."""

from apps.authn.models import ContactEmail
from apps.dynamic_forms.models import DynamicFormResponse
from apps.dynamic_forms.tests.api.support import FormApiTestCase, account_question
from apps.dynamic_forms.tests.helpers import make_member, question

ANSWERS = {"q_title": "Solar bikes"}


class AccessTests(FormApiTestCase):
    def test_login_required_refuses_guests(self):
        form, version = self.publish([question()], access_mode="login_required")
        response = self.submit(form, version, ANSWERS)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["code"], "login_required")

    def test_member_responses_are_linked_with_a_name_label(self):
        form, version = self.publish([question()], access_mode="login_required")
        member = make_member(email="kim@example.com", first_name="Kim", last_name="Park")
        self.client.force_authenticate(member)
        response = self.submit(form, version, ANSWERS)
        stored = DynamicFormResponse.objects.get(pk=response.data["id"])
        self.assertEqual((stored.member, stored.member_ref), (member, member.pk))
        self.assertEqual(stored.respondent_label, "Kim Park")
        self.assertEqual(stored.guest_ref, "")

    def test_restricted_forms_need_a_verified_email_in_an_allowed_domain_or_subdomain(self):
        form, version = self.publish([question()], access_mode="restricted", allowed_email_domains=["ucmerced.edu"])
        outsider = make_member(email="pat@gmail.com")
        ContactEmail.objects.create(
            member=outsider, email_address="pat@ucmerced.edu", email_type="secondary", verified=False
        )
        insider = make_member(email="lee@cs.ucmerced.edu")
        lookalike = make_member(email="eve@evilucmerced.edu")
        for member, status in ((outsider, 403), (lookalike, 403), (insider, 201)):
            with self.subTest(member=member.pk):
                self.client.force_authenticate(member)
                response = self.submit(form, version, ANSWERS)
                self.assertEqual(response.status_code, status)
                if status == 403:
                    self.assertEqual(response.data["code"], "not_eligible")
                    self.assertIn("@ucmerced.edu", response.data["detail"])

    def test_restricted_guests_must_sign_in_first(self):
        form, version = self.publish([question()], access_mode="restricted", allowed_email_domains=["ucmerced.edu"])
        self.assertEqual(self.submit(form, version, ANSWERS).data["code"], "login_required")

    def test_a_public_version_with_account_fields_is_refused(self):
        form, version = self.publish(
            [account_question("q_org", "organization", "Organization")], access_mode="login_required"
        )
        type(form).objects.filter(pk=form.pk).update(access_mode="public")
        self.client.force_authenticate(make_member(email="a@example.com"))
        response = self.submit(form, version, {"q_org": {"expected": ""}})
        self.assertEqual((response.status_code, response.data["code"]), (400, "invalid_request"))
