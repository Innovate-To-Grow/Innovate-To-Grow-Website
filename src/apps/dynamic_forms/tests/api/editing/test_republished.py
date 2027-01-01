"""Responses and drafts remain consistent when the publisher revises a live form."""

from apps.authn.models import ContactPhone
from apps.dynamic_forms.models import DynamicFormResponse
from apps.dynamic_forms.services.lifecycle import publish, save_draft
from apps.dynamic_forms.tests.api.support import FormApiTestCase, account_question
from apps.dynamic_forms.tests.helpers import choice_options, make_member, question


class PublishedChangesTests(FormApiTestCase):
    def setUp(self):
        super().setUp()
        self.member = make_member(email="member@example.org", first_name="Alex", last_name="Lee", middle_name="")
        self.client.force_authenticate(self.member)

    def republish(self, form, items, settings):
        save_draft(form, items=items, settings=settings, expected_revision=form.draft_revision, actor=None)
        return publish(form, actor=None, expected_revision=form.draft_revision)

    def test_one_per_account_includes_submissions_before_the_limit_was_enabled(self):
        form, version = self.publish([question()], access_mode="login_required")
        first = self.submit(form, version, {"q_title": "First"})
        self.assertEqual(first.status_code, 201)
        new = self.republish(form, [question()], {"submission_limit": {"mode": "one_per_account"}})
        self.assertEqual(self.client.get(self.url(form, "me/")).data["existing_response"]["id"], first.data["id"])
        duplicate = self.submit(form, new, {"q_title": "Second"})
        self.assertEqual((duplicate.status_code, duplicate.data["code"]), (409, "already_submitted"))
        self.client.force_authenticate(make_member(email="other@example.org"))
        self.assertEqual(self.submit(form, new, {"q_title": "Another member"}).status_code, 201)

    def test_member_draft_identifies_the_consent_version(self):
        options = {"allow_save_resume": True}

        def consent(statement):
            return question("q_ok", "consent", "Permission", required=True, config={"statement": statement})

        form, version = self.publish([consent("Join the event")], access_mode="login_required", settings=options)
        data = {"version_id": str(version.pk), "answers": {"q_ok": True}}
        self.assertEqual(self.client.put(self.url(form, "draft/"), data, format="json").status_code, 200)
        new = self.republish(form, [consent("Share my email")], options)
        draft = self.client.get(self.url(form, "me/")).data["draft"]
        self.assertEqual(draft["version_id"], str(version.pk))
        self.assertNotEqual(draft["version_id"], str(new.pk))

    def test_edit_keeps_cleared_optional_contacts_blank(self):
        ContactPhone.objects.create(member=self.member, phone_number="2095550100", verified=True)
        items = [
            question(),
            account_question("q_phone", "phone", "Phone"),
            account_question("q_email", "email", "Email"),
        ]
        form, version = self.publish(items, access_mode="login_required", settings={"allow_response_editing": True})
        answers = {"q_title": "Idea", "q_phone": {"contact_id": None}, "q_email": {"contact_id": None}}
        result = self.submit(form, version, answers)
        self.assertEqual(result.status_code, 201, result.data)
        url = self.url(form, f"responses/{result.data['id']}/")
        self.assertEqual(self.client.get(url).data["answers"], answers)

    def test_cleared_defaults_survive_resume_and_edit_without_filling_new_questions(self):
        items = [
            question(required=True),
            question("q_note", label="Note", default="Default note"),
            question("q_tags", "checkboxes", "Tags", config={"options": choice_options()}, default=["opt_a"]),
        ]
        settings = {"allow_response_editing": True, "allow_save_resume": True}
        form, version = self.publish(items, access_mode="login_required", settings=settings)
        cleared = {"q_title": "Idea", "q_note": None, "q_tags": None}
        data = {"version_id": str(version.pk), "answers": cleared}
        self.assertEqual(self.client.put(self.url(form, "draft/"), data, format="json").status_code, 200)
        saved = self.client.get(self.url(form, "me/")).data["draft"]
        self.assertEqual(saved["answers"], cleared)
        result = self.submit(form, version, saved["answers"])
        self.assertEqual(result.status_code, 201, result.data)
        url = self.url(form, f"responses/{result.data['id']}/")
        next_version = self.republish(form, [*items, question("q_new", label="New", default="New default")], settings)
        own = self.client.get(url).data["answers"]
        self.assertEqual(own, cleared)
        updated = {**own, "q_title": "New title", "q_new": "New default"}
        payload = {"version_id": str(next_version.pk), "answers": updated}
        self.assertEqual(self.client.put(url, payload, format="json").status_code, 200)
        self.assertEqual(self.client.get(url).data["answers"], updated)

    def test_required_middle_name_is_checked_for_typed_and_account_names(self):
        config = {"show_middle": True, "require_middle": True}
        items = [
            account_question("q_name", "full_name", "Name", required=True, config=config),
            question("q_typed", "full_name", "Other", required=True, config=config),
        ]
        form, version = self.publish(items, access_mode="login_required")
        name = {"first": "Alex", "middle": "", "last": "Lee"}
        result = self.submit(form, version, {"q_name": {"expected": name}, "q_typed": name})
        self.assertEqual(result.status_code, 400)
        self.assertEqual(result.data["field_errors"], {item["id"]: ["Enter a middle name."] for item in items})

    def test_response_source_uses_the_same_title_as_the_public_definition(self):
        form, version = self.publish([question()], title="Public title")
        form.title = "Unpublished title"
        form.save(update_fields=["title"])
        self.assertEqual(self.client.get(self.url(form)).data["title"], "Public title")
        self.assertEqual(self.submit(form, version, {"q_title": "row"}).status_code, 201)
        self.assertEqual(DynamicFormResponse.objects.get().source_title, "Public title")

    def test_edit_after_republish_accepts_files_already_attached_to_this_response(self):
        items = [question(), question("q_file", "file_upload", "Docs")]
        form, version = self.publish(items, settings={"allow_response_editing": True}, access_mode="login_required")
        upload_id = self.upload(form, version).data["id"]
        result = self.submit(form, version, {"q_title": "Original", "q_file": [upload_id]})
        form.title = "Renamed"
        form.save(update_fields=["title"])
        new = publish(form, actor=None, expected_revision=form.draft_revision)
        self.assertNotEqual(new.pk, version.pk)
        url = self.url(form, f"responses/{result.data['id']}/")
        data = {"version_id": str(new.pk), "answers": {"q_title": "Changed", "q_file": [upload_id]}}
        self.assertEqual(self.client.put(url, data, format="json").status_code, 200)
        self.assertEqual(self.client.get(url).data["answers"]["q_file"], [upload_id])
