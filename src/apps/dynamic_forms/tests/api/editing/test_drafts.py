"""``GET|PUT|DELETE /dynamic-forms/<slug>/draft/``: a member's saved progress (DESIGN 5.5)."""

import json
import uuid

from rest_framework.test import APIClient

from apps.authn.models import ContactEmail
from apps.dynamic_forms.constants import ResponseStatus
from apps.dynamic_forms.models import DynamicForm, DynamicFormResponse
from apps.dynamic_forms.tests.api.support import FormApiTestCase, account_question, email_question
from apps.dynamic_forms.tests.helpers import make_member, publish_form, question

SAVE = {"allow_save_resume": True}
ITEMS = [
    question(required=True),
    question("q_count", "number", "Count"),
    question("q_tags", "checkboxes", "Tags", config={"options": [{"id": "a", "label": "A"}]}),
    email_question(),
    account_question("q_contact", "email", "Contact"),
    account_question("q_org", "organization", "Organization"),
    account_question("q_name", "full_name", "Name"),
]


class DraftTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        self.form, self.version = self.publish(ITEMS, access_mode="login_required", settings=SAVE)
        self.member = make_member(email="kim@example.com", organization="UCM")
        self.client.force_authenticate(self.member)
        self.draft_url = self.url(self.form, "draft/")

    def put(self, answers, *, version=None, client=None):
        body = {"version_id": str((version or self.version).pk), "answers": answers}
        return (client or self.client).put(self.draft_url, body, format="json")

    def test_progress_is_saved_without_proofs_or_account_values(self):
        contact = ContactEmail.objects.get(member=self.member)
        answers = {
            "q_title": "Bikes",
            "q_count": 3,
            "q_tags": ["a"],
            "q_email": {"value": "team@example.com", "challenge_id": "c", "verification_token": "secret-token"},
            "q_contact": {"contact_id": str(contact.pk), "extra": "x"},
            "q_org": {"expected": "UCM"},
            "q_name": {"expected": {"first": "Kim"}},
            "q_unknown": "dropped",
            "sec_intro": "dropped",
        }
        response = self.put(answers)
        self.assertEqual(response.status_code, 200, response.data)
        expected = {
            "q_title": "Bikes",
            "q_count": 3,
            "q_tags": ["a"],
            "q_email": {"value": "team@example.com"},
            "q_contact": {"contact_id": str(contact.pk)},
        }
        self.assertEqual(response.data["answers"], expected)
        self.assertEqual(response.data["version_id"], str(self.version.pk))
        self.assertEqual(response["Cache-Control"], "private, no-store")
        draft = DynamicFormResponse.objects.get(status=ResponseStatus.DRAFT)
        self.assertEqual((draft.member, draft.number, draft.submitted_at), (self.member, None, None))
        self.assertNotIn("secret-token", json.dumps(draft.answers))
        self.assertEqual(self.client.get(self.draft_url).data, response.data)

    def test_odd_shapes_are_dropped_rather_than_stored(self):
        answers = {
            "q_title": "x" * 20_001,
            "q_count": float("inf"),
            "q_tags": [1, 2],
            "q_email": {"value": 5},
            "q_contact": "kim@example.com",
            "q_org": {"nested": {"deep": True}},
        }
        response = self.client.put(
            self.draft_url,
            json.dumps({"version_id": str(self.version.pk), "answers": answers}).replace("Infinity", "1e999"),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["answers"], {})

    def test_saving_again_replaces_the_one_draft(self):
        self.put({"q_title": "First"})
        self.put({"q_count": 2})
        self.assertEqual(DynamicFormResponse.objects.filter(status=ResponseStatus.DRAFT).count(), 1)
        self.assertEqual(self.client.get(self.draft_url).data["answers"], {"q_count": 2})

    def test_only_explicit_clears_of_known_typed_questions_are_retained(self):
        response = self.put({"q_title": None, "q_tags": None, "q_org": None, "q_unknown": None, "q_count": {"bad": 1}})
        expected = {"q_title": None, "q_tags": None}
        self.assertEqual(response.data["answers"], expected)
        self.assertEqual(self.client.get(self.url(self.form, "me/")).data["draft"]["answers"], expected)

    def test_late_save_cannot_restore_a_submitted_draft_or_overwrite_the_next_attempt(self):
        key = uuid.uuid4()
        stale = {"version_id": str(self.version.pk), "submission_key": str(key), "answers": {"q_title": "Draft"}}
        self.assertEqual(self.client.put(self.draft_url, stale, format="json").status_code, 200)
        result = self.submit(self.form, self.version, {"q_title": "Final", "q_org": {"expected": "UCM"}}, key=key)
        self.assertEqual(result.status_code, 201, result.data)
        late = self.client.put(self.draft_url, stale, format="json")
        self.assertEqual((late.status_code, late.data["code"]), (409, "already_submitted"))
        self.assertIsNone(self.client.get(self.url(self.form, "me/")).data["draft"])
        fresh = {**stale, "submission_key": str(uuid.uuid4()), "answers": {"q_title": "New"}}
        self.assertEqual(self.client.put(self.draft_url, fresh, format="json").status_code, 200)
        self.assertEqual(self.client.put(self.draft_url, stale, format="json").status_code, 409)
        self.assertEqual(self.client.get(self.draft_url).data["answers"], fresh["answers"])

    def test_get_and_delete(self):
        self.assertEqual(self.client.get(self.draft_url).status_code, 404)
        self.assertEqual(self.client.delete(self.draft_url).status_code, 204)
        self.put({"q_title": "Bikes"})
        self.assertEqual(self.client.delete(self.draft_url).status_code, 204)
        self.assertFalse(DynamicFormResponse.objects.exists())

    def test_submitting_deletes_the_draft_and_drafts_never_count(self):
        self.put({"q_title": "Bikes"})
        self.form.refresh_from_db()
        self.assertEqual(self.form.next_number, 1)
        response = self.submit(self.form, self.version, {"q_title": "Bikes", "q_org": {"expected": "UCM"}})
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["number"], 1)
        self.assertEqual(list(DynamicFormResponse.objects.values_list("status", flat=True)), [ResponseStatus.SUBMITTED])

    def test_drafts_are_private_to_their_member(self):
        self.put({"q_title": "Mine"})
        other = APIClient()
        other.force_authenticate(make_member(email="lee@example.com"))
        self.assertEqual(other.get(self.draft_url).status_code, 404)
        self.assertEqual(other.delete(self.draft_url).status_code, 204)
        self.assertEqual(DynamicFormResponse.objects.count(), 1)
        self.assertEqual(APIClient().get(self.draft_url).status_code, 401)

    def test_a_too_large_draft_is_refused(self):
        answers = {"q_title": "x" * 20_000, **{f"q_{index}": "x" for index in range(3)}}
        answers.update({"q_tags": ["y" * 2_000] * 100})
        response = self.put(answers)
        self.assertEqual((response.status_code, response.data["code"]), (400, "draft_too_large"))
        self.assertFalse(DynamicFormResponse.objects.exists())

    def test_stale_versions_closed_forms_and_bad_bodies_are_refused(self):
        self.form.draft_schema = {"items": [*ITEMS, question("q_more", label="More")]}
        self.form.save()
        newer = publish_form(self.form)
        self.assertEqual(self.put({"q_title": "x"}).data["code"], "stale_version")
        self.assertEqual(self.put({"q_title": "x"}, version=newer).status_code, 200)
        DynamicForm.objects.filter(pk=self.form.pk).update(lifecycle_state="closed")
        self.assertEqual(self.put({"q_title": "x"}, version=newer).data["code"], "form_closed")
        bad = self.client.put(self.draft_url, {"version_id": str(newer.pk), "answers": []}, format="json")
        self.assertEqual((bad.status_code, bad.data["code"]), (400, "invalid_request"))


class DraftAvailabilityTests(FormApiTestCase):
    def test_forms_without_save_and_resume_have_no_drafts(self):
        form, version = self.publish([question()], access_mode="login_required")
        self.client.force_authenticate(make_member(email="kim@example.com"))
        body = {"version_id": str(version.pk), "answers": {}}
        for response in (
            self.client.get(self.url(form, "draft/")),
            self.client.put(self.url(form, "draft/"), body, format="json"),
            self.client.delete(self.url(form, "draft/")),
        ):
            self.assertEqual((response.status_code, response.data["code"]), (404, "not_found"))

    def test_restricted_members_outside_the_domains_cannot_save(self):
        form, version = self.publish(
            [question()], access_mode="restricted", allowed_email_domains=["ucmerced.edu"], settings=SAVE
        )
        self.client.force_authenticate(make_member(email="kim@example.com"))
        response = self.client.put(
            self.url(form, "draft/"), {"version_id": str(version.pk), "answers": {}}, format="json"
        )
        self.assertEqual((response.status_code, response.data["code"]), (403, "not_eligible"))
