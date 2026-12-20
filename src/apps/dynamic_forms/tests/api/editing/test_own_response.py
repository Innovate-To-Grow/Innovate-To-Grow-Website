"""``GET|PUT /dynamic-forms/<slug>/responses/<id>/``: a member's own response, its edit window and revisions."""

from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APIClient

from apps.authn.models import ContactEmail
from apps.dynamic_forms.constants import AuditAction
from apps.dynamic_forms.models import (
    DynamicForm,
    DynamicFormAuditEvent,
    DynamicFormResponse,
    DynamicFormResponseRevision,
)
from apps.dynamic_forms.tests.api.support import FormApiTestCase, account_question, email_question
from apps.dynamic_forms.tests.helpers import make_member, publish_form, question

EDITING = {"allow_response_editing": True, "edit_window_hours": 24}
ITEMS = [
    question(required=True),
    email_question(required=True, accept_account=False),
    account_question("q_contact", "email", "Contact"),
    account_question("q_org", "organization", "Organization"),
]


class OwnResponseTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = self.publish(ITEMS, access_mode="login_required", settings=EDITING)
        self.member = make_member(email="kim@example.com", first_name="Kim", last_name="Park", organization="UCM")
        self.contact = ContactEmail.objects.get(member=self.member)
        self.client.force_authenticate(self.member)
        self.email = self.verified_answer(self.form, self.version, "q_email", "team@example.com")
        created = self.submit(self.form, self.version, self.answers(q_email=self.email))
        self.assertEqual(created.status_code, 201, created.data)
        self.response_id = created.data["id"]
        self.assertIsNotNone(created.data["editable_until"])

    def answers(self, **overrides) -> dict:
        answers = {
            "q_title": "Bikes",
            "q_contact": {"contact_id": str(self.contact.pk)},
            "q_org": {"expected": "UCM"},
        }
        return {**answers, **overrides}

    def detail_url(self, response_id=None):
        return self.url(self.form, f"responses/{response_id or self.response_id}/")

    def put(self, answers, *, version=None):
        body = {"version_id": str((version or self.version).pk), "answers": answers}
        return self.client.put(self.detail_url(), body, format="json")

    def test_the_owner_reads_the_answers_in_the_submit_encoding(self):
        response = self.client.get(self.detail_url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(response.data["version"], {"id": str(self.version.pk), "number": 1})
        self.assertTrue(response.data["can_edit"])
        self.assertEqual(
            response.data["answers"],
            {"q_title": "Bikes", "q_email": "team@example.com", "q_contact": {"contact_id": str(self.contact.pk)}},
        )
        self.assertEqual(response.data["verified_fields"], ["q_email"])
        self.assertEqual(response.data["files"], {})  # no file questions

    def test_a_deleted_contact_is_left_for_the_member_to_choose_again(self):
        other = ContactEmail.objects.create(member=self.member, email_address="kim2@example.com", email_type="other")
        self.put(self.answers(q_email="team@example.com", q_contact={"contact_id": str(other.pk)}))
        other.delete()
        self.assertNotIn("q_contact", self.client.get(self.detail_url()).data["answers"])

    def test_nobody_else_can_read_or_edit_it(self):
        intruder = APIClient()
        intruder.force_authenticate(make_member(email="eve@example.com"))
        self.assertEqual(intruder.get(self.detail_url()).status_code, 404)
        body = {"version_id": str(self.version.pk), "answers": self.answers()}
        self.assertEqual(intruder.put(self.detail_url(), body, format="json").status_code, 404)
        self.assertEqual(APIClient().get(self.detail_url()).status_code, 401)
        self.assertEqual(self.client.get(self.detail_url("8b0d5f9e-9d4f-4cbe-8f8e-000000000000")).status_code, 404)

    def test_an_edit_keeps_a_verified_value_and_stores_a_revision(self):
        response = self.put(self.answers(q_email="team@example.com", q_title="Better bikes"))

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["id"], self.response_id)
        stored = DynamicFormResponse.objects.get(pk=self.response_id)
        self.assertEqual(stored.revision, 2)
        entries = {entry["id"]: entry for entry in stored.answers["items"]}
        self.assertEqual(entries["q_title"]["value"], "Better bikes")
        self.assertEqual((entries["q_email"]["verified"], entries["q_email"]["verification"]), (True, "form_code"))
        revision = DynamicFormResponseRevision.objects.get(response=stored)
        self.assertEqual((revision.number, revision.editor_kind, revision.edited_by), (1, "respondent", self.member))
        self.assertEqual(revision.answers["items"][0]["value"], "Bikes")
        event = DynamicFormAuditEvent.objects.get(action=AuditAction.RESPONSE_EDITED)
        self.assertEqual(event.details, {"revision": 2, "editor": "respondent"})

    def test_a_changed_verified_value_needs_a_new_proof(self):
        response = self.put(self.answers(q_email="new@example.com"))
        self.assertEqual((response.status_code, response.data["code"]), (409, "verification_required"))
        proof = self.verified_answer(self.form, self.version, "q_email", "new@example.com")
        self.assertEqual(self.put(self.answers(q_email=proof)).status_code, 200)

    def test_answers_are_validated_again(self):
        response = self.put(self.answers(q_title="", q_email="team@example.com"))
        self.assertEqual(response.data["field_errors"], {"q_title": ["This question is required."]})

    def test_edits_follow_the_current_published_version(self):
        self.form.draft_schema = {"items": [*ITEMS, question("q_more", label="More")]}
        self.form.save()
        newer = publish_form(self.form)
        stale = self.put(self.answers(q_email="team@example.com"))
        self.assertEqual((stale.status_code, stale.data["code"]), (409, "stale_version"))
        response = self.put(self.answers(q_email="team@example.com", q_more="Extra"), version=newer)
        self.assertEqual(response.status_code, 200, response.data)
        stored = DynamicFormResponse.objects.get(pk=self.response_id)
        self.assertEqual(stored.version, newer)
        self.assertEqual(self.client.get(self.detail_url()).data["version"]["number"], 2)

    def test_the_window_and_the_forms_state_close_editing(self):
        DynamicFormResponse.objects.filter(pk=self.response_id).update(edit_until=timezone.now() - timedelta(seconds=1))
        self.assertFalse(self.client.get(self.detail_url()).data["can_edit"])
        closed = self.put(self.answers(q_email="team@example.com"))
        self.assertEqual((closed.status_code, closed.data["code"]), (409, "edit_not_allowed"))
        DynamicFormResponse.objects.filter(pk=self.response_id).update(edit_until=timezone.now() + timedelta(hours=1))
        DynamicForm.objects.filter(pk=self.form.pk).update(lifecycle_state="closed")
        self.assertEqual(self.put(self.answers(q_email="team@example.com")).data["code"], "form_closed")

    def test_editing_turned_off_in_the_current_version_stops_edits(self):
        self.form.draft_settings = {}
        self.form.draft_schema = {"items": ITEMS}
        self.form.save()
        publish_form(self.form)
        self.assertFalse(self.client.get(self.detail_url()).data["can_edit"])
        self.assertEqual(self.put(self.answers(q_email="team@example.com")).data["code"], "edit_not_allowed")


class LimitedEditTests(FormApiTestCase):
    def test_an_edit_cannot_take_another_respondents_email(self):
        settings = {**EDITING, "submission_limit": {"mode": "one_per_email", "field_id": "q_email"}}
        form, version = self.publish([email_question(required=True)], access_mode="login_required", settings=settings)
        first, second = make_member(email="a@example.com"), make_member(email="b@example.com")
        for member, address in ((first, "a@example.com"), (second, "b@example.com")):
            self.client.force_authenticate(member)
            self.assertEqual(self.submit(form, version, {"q_email": address}).status_code, 201)
        own = DynamicFormResponse.objects.get(member=second)
        body = {
            "version_id": str(version.pk),
            "answers": {"q_email": self.verified_answer(form, version, "q_email", "a@example.com")},
        }
        response = self.client.put(self.url(form, f"responses/{own.pk}/"), body, format="json")
        self.assertEqual((response.status_code, response.data["code"]), (409, "already_submitted"))
        self.assertNotIn("response_id", response.data)
        same = {"version_id": str(version.pk), "answers": {"q_email": "b@example.com"}}
        self.assertEqual(self.client.put(self.url(form, f"responses/{own.pk}/"), same, format="json").status_code, 200)

    def test_guest_responses_are_never_reachable(self):
        form, version = self.publish([question()])
        created = self.submit(form, version, {"q_title": "x"})
        self.client.force_authenticate(make_member(email="m@example.com"))
        self.assertEqual(self.client.get(self.url(form, f"responses/{created.data['id']}/")).status_code, 404)
