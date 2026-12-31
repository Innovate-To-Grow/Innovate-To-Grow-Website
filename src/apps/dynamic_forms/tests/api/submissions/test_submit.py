"""``POST /dynamic-forms/<slug>/responses/``: a guest's submission, its snapshot, numbering and answer validation."""

import json

from apps.authn.models import Member
from apps.dynamic_forms.constants import ResponseStatus
from apps.dynamic_forms.models import DynamicFormResponse
from apps.dynamic_forms.tests.api.support import FormApiTestCase
from apps.dynamic_forms.tests.helpers import choice_options, layout, question

ANSWERS = {"q_title": "Solar bikes", "q_summary": "Line one\nLine two", "q_track": "opt_b"}


class SubmitTests(FormApiTestCase):
    def test_a_guest_submits_and_the_snapshot_keeps_wording_and_labels(self):
        form, version = self.publish(settings={"confirmation": {"type": "message", "message": "Thanks!"}})
        members_before = Member.objects.count()

        response = self.submit(form, version, ANSWERS)

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(
            set(response.data), {"id", "number", "submitted_at", "confirmation", "editable_until", "form_open"}
        )
        self.assertTrue(response.data["form_open"])
        self.assertEqual(response.data["number"], 1)
        self.assertEqual(response.data["confirmation"], {"type": "message", "message": "Thanks!", "redirect_url": ""})
        self.assertIsNone(response.data["editable_until"])
        self.assertEqual(response["Cache-Control"], "private, no-store")
        stored = DynamicFormResponse.objects.get(pk=response.data["id"])
        self.assertEqual(stored.status, ResponseStatus.SUBMITTED)
        self.assertEqual(stored.version, version)
        self.assertIsNone(stored.member)
        self.assertIsNone(stored.member_ref)
        self.assertEqual(len(stored.guest_ref), 64)
        self.assertEqual(stored.respondent_label, "Guest")
        self.assertEqual((stored.source_kind, stored.source_route), ("standalone", f"/forms/{form.slug}"))
        self.assertEqual(stored.source_title, form.title)
        entries = {entry["id"]: entry for entry in stored.answers["items"]}
        self.assertEqual(list(entries), ["q_title", "q_summary", "q_track"])
        self.assertEqual(entries["q_track"]["labels"], ["Option B"])
        self.assertEqual(entries["q_title"]["label"], "Project title")
        self.assertEqual(Member.objects.count(), members_before)
        form.refresh_from_db()
        self.assertEqual(form.next_number, 2)

    def test_numbers_are_assigned_per_form_in_order(self):
        form, version = self.publish()
        numbers = [self.submit(form, version, ANSWERS).data["number"] for _ in range(3)]
        self.assertEqual(numbers, [1, 2, 3])

    def test_unanswered_optional_questions_are_stored_as_null(self):
        form, version = self.publish()
        response = self.submit(form, version, {"q_title": "Only this"})
        self.assertEqual(response.status_code, 201)
        stored = DynamicFormResponse.objects.get(pk=response.data["id"])
        summary = next(entry for entry in stored.answers["items"] if entry["id"] == "q_summary")
        self.assertEqual((summary["value"], summary["display"]), (None, ""))

    def test_redirect_confirmation_and_full_name_label(self):
        items = [question("q_name", "full_name", "Your name", required=True), question()]
        settings = {"confirmation": {"type": "redirect", "redirect_url": "/thanks"}}
        form, version = self.publish(items, settings=settings)
        response = self.submit(form, version, {"q_name": {"first": "Jane", "middle": "", "last": "Doe"}})
        self.assertEqual(response.data["confirmation"]["type"], "redirect")
        self.assertEqual(response.data["confirmation"]["redirect_url"], "/thanks")
        self.assertEqual(DynamicFormResponse.objects.get(pk=response.data["id"]).respondent_label, "Jane Doe")

    def test_answer_problems_are_reported_per_question(self):
        items = [
            layout(),
            question("q_title", required=True, error_message="Give your project a title."),
            question("q_count", "number", "Team size", config={"min": 1, "max": 5}),
            question("q_track", "single_choice", "Track", config={"options": choice_options()}),
            question("q_agree", "consent", "Consent", required=True, config={"statement": "I agree."}),
        ]
        form, version = self.publish(items)
        answers = {"q_count": 9, "q_track": "opt_zzz", "q_agree": False, "sec_intro": "x", "q_forged": "y"}

        response = self.submit(form, version, answers)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "invalid_answers")
        errors = response.data["field_errors"]
        self.assertEqual(set(errors), {"q_title", "q_count", "q_track", "q_agree", "sec_intro", "q_forged"})
        self.assertEqual(errors["q_title"], ["Give your project a title."])
        self.assertEqual(errors["q_agree"], ["This question is required."])
        self.assertFalse(DynamicFormResponse.objects.exists())

    def test_overlong_unknown_keys_are_reported_without_echoing_them(self):
        form, version = self.publish()
        response = self.submit(form, version, {**ANSWERS, "k" * 80: "x"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("__all__", response.data["field_errors"])
        self.assertNotIn("k" * 80, json.dumps(response.data))

    def test_malformed_bodies_are_invalid_requests(self):
        form, version = self.publish()
        url = self.url(form, "responses/")
        bodies = (
            {},
            {**self.payload(version, ANSWERS), "version_id": "nope"},
            {**self.payload(version, ANSWERS), "answers": ["q_title"]},
            {**self.payload(version, ANSWERS), "source": "standalone"},
        )
        for body in bodies:
            with self.subTest(body=body):
                response = self.client.post(url, body, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data["code"], "invalid_request")
        broken = self.client.post(url, "{not json", content_type="application/json")
        self.assertEqual((broken.status_code, broken.data["code"]), (400, "invalid_request"))

    def test_a_stale_version_is_refused_with_the_current_one(self):
        form, old = self.publish()
        form.draft_schema = {"items": [question("q_new", label="New question")]}
        form.draft_revision += 1
        form.save()
        from apps.dynamic_forms.tests.helpers import publish_form

        new = publish_form(form)
        response = self.submit(form, old, ANSWERS)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "stale_version")
        self.assertEqual(response.data["version"], {"id": str(new.pk), "number": 2})

    def test_unknown_or_unpublished_forms_are_404(self):
        response = self.client.post("/dynamic-forms/missing/responses/", {}, format="json")
        self.assertEqual(response.status_code, 400)  # the body is checked first: nothing is looked up
        form, version = self.publish()
        body = self.payload(version, ANSWERS)
        self.assertEqual(self.client.post("/dynamic-forms/missing/responses/", body, format="json").status_code, 404)

    def test_a_signed_in_visitor_of_a_public_form_stays_unlinked(self):
        from apps.dynamic_forms.tests.helpers import make_member

        form, version = self.publish()
        member = make_member(email="sam@example.com", first_name="Sam", last_name="Lee")
        self.client.force_authenticate(member)
        response = self.submit(form, version, ANSWERS)
        stored = DynamicFormResponse.objects.get(pk=response.data["id"])
        self.assertIsNone(stored.member)
        self.assertIsNone(stored.member_ref)
        self.assertEqual(stored.respondent_label, "Guest")
        self.assertTrue(stored.guest_ref)

    def test_an_invalid_bearer_token_submits_as_a_guest(self):
        form, version = self.publish()
        self.client.credentials(HTTP_AUTHORIZATION="Bearer expired-or-garbage")
        self.assertEqual(self.submit(form, version, ANSWERS).status_code, 201)
