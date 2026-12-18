"""Error shapes and defensive paths: bounded unknown-key reports, DRF refusals with a ``code``, a lost unique race
on an edit, and drafts that only keep well-formed contact choices."""

from unittest.mock import patch

from django.db import IntegrityError

from apps.dynamic_forms.models import DynamicFormResponse, DynamicFormResponseRevision
from apps.dynamic_forms.services.submissions.answers.validate import MAX_REPORTED_UNKNOWN
from apps.dynamic_forms.tests.api.support import FormApiTestCase, account_question
from apps.dynamic_forms.tests.helpers import make_member, question


class ErrorShapeTests(FormApiTestCase):
    def test_only_the_first_unknown_keys_are_echoed(self):
        form, version = self.publish([question()])
        junk = {f"k{index:05d}": "x" for index in range(500)}
        response = self.submit(form, version, {"q_title": "Bikes", **junk})
        self.assertEqual((response.status_code, response.data["code"]), (400, "invalid_answers"))
        self.assertEqual(len(response.data["field_errors"]), MAX_REPORTED_UNKNOWN + 1)
        self.assertIn("__all__", response.data["field_errors"])
        self.assertNotIn("k00499", response.data["field_errors"])

    def test_drf_refusals_carry_a_code(self):
        form, _version = self.publish([question()])
        anonymous = self.client.get(self.url(form, "me/"))
        self.assertEqual((anonymous.status_code, anonymous.data["code"]), (401, "not_authenticated"))
        not_allowed = self.client.patch(self.url(form, "responses/"), {}, format="json")
        self.assertEqual((not_allowed.status_code, not_allowed.data["code"]), (405, "method_not_allowed"))
        wrong_type = self.client.post(self.url(form, "responses/"), "x=1", content_type="text/plain")
        self.assertEqual((wrong_type.status_code, wrong_type.data["code"]), (415, "unsupported_media_type"))
        self.assertEqual(wrong_type["Cache-Control"], "private, no-store")


class EditRaceTests(FormApiTestCase):
    def test_a_unique_constraint_lost_on_an_edit_is_a_conflict_and_keeps_no_revision(self):
        settings = {"allow_response_editing": True, "edit_window_hours": 24}
        form, version = self.publish([question()], access_mode="login_required", settings=settings)
        self.client.force_authenticate(make_member(email="kim@example.com"))
        created = self.submit(form, version, {"q_title": "Bikes"})
        self.assertEqual(created.status_code, 201, created.data)
        body = {"version_id": str(version.pk), "answers": {"q_title": "Trains"}}
        with patch.object(DynamicFormResponse, "save", side_effect=IntegrityError("unique")):
            response = self.client.put(self.url(form, f"responses/{created.data['id']}/"), body, format="json")
        self.assertEqual((response.status_code, response.data["code"]), (409, "submission_conflict"))
        self.assertFalse(DynamicFormResponseRevision.objects.exists())
        self.assertEqual(DynamicFormResponse.objects.get().answers["items"][0]["value"], "Bikes")


class DraftContactTests(FormApiTestCase):
    def test_contact_choices_are_kept_only_as_canonical_ids(self):
        items = [account_question("q_a", "email", "A"), account_question("q_b", "phone", "B")]
        items += [account_question("q_c", "email", "C"), account_question("q_d", "email", "D")]
        form, version = self.publish(items, access_mode="login_required", settings={"allow_save_resume": True})
        self.client.force_authenticate(make_member(email="kim@example.com"))
        answers = {
            "q_a": {"contact_id": "8B0D5F9E9D4F4CBE8F8E000000000001"},
            "q_b": {"contact_id": None},
            "q_c": {"contact_id": "not-a-uuid"},
            "q_d": {"contact_id": "8" * 100},
        }
        response = self.client.put(
            self.url(form, "draft/"), {"version_id": str(version.pk), "answers": answers}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.data)
        expected = {"q_a": {"contact_id": "8b0d5f9e-9d4f-4cbe-8f8e-000000000001"}, "q_b": {"contact_id": None}}
        self.assertEqual(response.data["answers"], expected)
