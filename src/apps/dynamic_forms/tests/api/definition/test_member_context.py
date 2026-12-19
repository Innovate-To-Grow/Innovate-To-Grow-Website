"""``GET /dynamic-forms/<slug>/me/``: the signed-in member's private view of a form (strict JWT, no-store)."""

from datetime import timedelta

from django.utils import timezone
from rest_framework_simplejwt.tokens import RefreshToken

from apps.authn.models import ContactEmail, ContactPhone
from apps.dynamic_forms.constants import ResponseStatus
from apps.dynamic_forms.models import DynamicFormResponse
from apps.dynamic_forms.tests.api.support import FormApiTestCase, account_question
from apps.dynamic_forms.tests.helpers import make_member, question

LINKED_ITEMS = [
    account_question("q_name", "full_name", "Name"),
    account_question("q_org", "organization", "Organization"),
    account_question("q_role", "job_title", "Job title"),
    account_question("q_email", "email", "Email"),
    account_question("q_phone", "phone", "Phone"),
]


class MemberContextTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        self.member = make_member(
            email="alex@ucmerced.edu", first_name="Alex", middle_name="J", last_name="Example", organization="UCM"
        )
        self.member.title = "Student"
        self.member.save()
        self.client.force_authenticate(self.member)

    def test_account_values_contacts_and_trusted_channels_for_linked_questions(self):
        form, _version = self.publish(LINKED_ITEMS, access_mode="login_required")
        primary = ContactEmail.objects.get(member=self.member)
        other = ContactEmail.objects.create(
            member=self.member, email_address="alex@example.com", email_type="other", verified=False
        )
        unverified = ContactPhone.objects.create(member=self.member, phone_number="2095550101", verified=False)
        verified = ContactPhone.objects.create(member=self.member, phone_number="2095550100", verified=True)

        response = self.client.get(self.url(form, "me/"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        data = response.data
        self.assertEqual(data["eligibility"], {"eligible": True, "code": "", "detail": ""})
        self.assertIsNone(data["existing_response"])
        self.assertIsNone(data["draft"])
        self.assertEqual(
            data["profile"],
            {
                "first_name": "Alex",
                "middle_name": "J",
                "last_name": "Example",
                "organization": "UCM",
                "job_title": "Student",
            },
        )
        self.assertEqual(
            data["emails"],
            [
                {
                    "id": str(primary.pk),
                    "address": "alex@ucmerced.edu",
                    "type": "primary",
                    "is_primary": True,
                    "verified": True,
                },
                {
                    "id": str(other.pk),
                    "address": "alex@example.com",
                    "type": "other",
                    "is_primary": False,
                    "verified": False,
                },
            ],
        )
        self.assertEqual(
            data["phones"],
            [
                {
                    "id": str(verified.pk),
                    "e164": "+12095550100",
                    "display": "(209) 555-0100",
                    "verified": True,
                    "is_default": True,
                },
                {
                    "id": str(unverified.pk),
                    "e164": "+12095550101",
                    "display": "(209) 555-0101",
                    "verified": False,
                    "is_default": False,
                },
            ],
        )
        kinds = sorted(channel["kind"] for channel in data["trusted_channels"])
        self.assertEqual(kinds, ["email", "phone"])
        for channel in data["trusted_channels"]:
            self.assertEqual(set(channel), {"kind", "contact_id", "masked"})
            self.assertNotIn("alex@ucmerced.edu", channel["masked"])

    def test_forms_without_linked_questions_read_no_account_data(self):
        form, _version = self.publish()
        data = self.client.get(self.url(form, "me/")).data
        self.assertEqual(data["profile"], {})
        self.assertEqual(data["trusted_channels"], [])
        self.assertNotIn("emails", data)
        self.assertNotIn("phones", data)
        self.assertIsNone(data["existing_response"])

    def test_restricted_eligibility_needs_a_verified_email_in_an_allowed_domain(self):
        form, _version = self.publish(
            [question()], access_mode="restricted", allowed_email_domains=["ucmerced.edu", "uc.edu"]
        )
        self.client.force_authenticate(make_member(email="pat@gmail.com"))
        data = self.client.get(self.url(form, "me/")).data
        self.assertEqual(data["eligibility"]["code"], "not_eligible")
        self.assertFalse(data["eligibility"]["eligible"])
        self.assertIn("@ucmerced.edu or @uc.edu", data["eligibility"]["detail"])

        self.client.force_authenticate(self.member)
        self.assertTrue(self.client.get(self.url(form, "me/")).data["eligibility"]["eligible"])

    def test_existing_response_and_draft_of_a_member_only_form(self):
        settings = {"allow_save_resume": True, "allow_response_editing": True, "edit_window_hours": 24}
        form, version = self.publish([question()], access_mode="login_required", settings=settings)
        now = timezone.now()
        submitted = DynamicFormResponse.objects.create(
            form=form,
            version=version,
            status=ResponseStatus.SUBMITTED,
            number=1,
            submitted_at=now,
            member=self.member,
            edit_until=now + timedelta(hours=24),
        )
        DynamicFormResponse.objects.create(
            form=form,
            version=version,
            status=ResponseStatus.DRAFT,
            member=self.member,
            answers={"format": "draft", "values": {"q_title": "Half done"}},
        )

        data = self.client.get(self.url(form, "me/")).data

        self.assertEqual(data["existing_response"]["id"], str(submitted.pk))
        self.assertEqual(data["existing_response"]["number"], 1)
        self.assertTrue(data["existing_response"]["can_edit"])
        self.assertIsNotNone(data["existing_response"]["editable_until"])
        self.assertEqual(data["draft"]["answers"], {"q_title": "Half done"})

    def test_other_members_responses_are_never_shown(self):
        form, version = self.publish([question()], access_mode="login_required")
        DynamicFormResponse.objects.create(
            form=form, version=version, status=ResponseStatus.SUBMITTED, number=1, member=make_member(email="o@x.org")
        )
        data = self.client.get(self.url(form, "me/")).data
        self.assertIsNone(data["existing_response"])
        self.assertIsNone(data["draft"])

    def test_requires_a_valid_token(self):
        form, _version = self.publish()
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.url(form, "me/")).status_code, 401)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer not-a-token")
        self.assertEqual(self.client.get(self.url(form, "me/")).status_code, 401)
        token = RefreshToken.for_user(self.member).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        self.assertEqual(self.client.get(self.url(form, "me/")).status_code, 200)

    def test_unpublished_form_is_404(self):
        response = self.client.get("/dynamic-forms/missing-form/me/")
        self.assertEqual(response.status_code, 404)
