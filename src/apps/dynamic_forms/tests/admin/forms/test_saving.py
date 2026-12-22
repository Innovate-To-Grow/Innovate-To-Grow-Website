"""Saving the builder page: the draft goes through ``save_draft`` with the revision the page was opened at; a save
that lost a race keeps every posted edit on the page; a failed save keeps the posted questions and counts as
unsaved; access changes must keep the published version valid; the add view registers the creator as owner."""

from django.urls import reverse

from apps.dynamic_forms.access import form_capabilities
from apps.dynamic_forms.admin.form_admin.draft_fields import SETTINGS_FIELDS
from apps.dynamic_forms.constants import CAPABILITIES, AuditAction
from apps.dynamic_forms.models import DynamicForm
from apps.dynamic_forms.services.lifecycle import save_draft
from apps.dynamic_forms.tests.helpers import make_form, make_published_form, question, sample_items

from ..support import AdminCase, admin_user, builder_config, builder_data, grant

STALE = "Someone else saved this form after you opened it. Your edits are still here; review them and save again."


def change_url(form):
    return reverse("admin:dynamic_forms_dynamicform_change", args=[form.pk])


class DraftSaveTests(AdminCase):
    def setUp(self):
        super().setUp()
        self.form = make_form(owner=self.owner)
        self.url = change_url(self.form)

    def test_save_stores_the_draft_and_bumps_the_revision(self):
        page = self.client.get(self.url)
        items = [*sample_items(), question("q_extra", "short_text", "Team name")]
        data = builder_data(page, items, title="Renamed", confirmation_type="message", confirmation_message="Thanks!")
        response = self.client.post(self.url, data)
        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        self.form.refresh_from_db()
        self.assertEqual(self.form.title, "Renamed")
        self.assertEqual(self.form.draft_revision, 2)
        self.assertEqual(self.form.draft_schema["items"][-1]["id"], "q_extra")
        self.assertEqual(self.form.draft_settings["confirmation"]["message"], "Thanks!")
        self.assertEqual(self.audit_actions(self.form).count(AuditAction.FORM_UPDATED), 2)

    def test_unchanged_draft_is_not_saved_again(self):
        page = self.client.get(self.url)
        self.client.post(self.url, builder_data(page))
        self.form.refresh_from_db()
        self.assertEqual(self.form.draft_revision, 1)

    def test_stale_save_keeps_the_posted_input(self):
        page = self.client.get(self.url)
        save_draft(self.form, items=sample_items()[:2], settings={}, expected_revision=1, actor=self.owner)
        items = [*sample_items(), question("q_mine", "short_text", "My new question")]
        response = self.client.post(self.url, builder_data(page, items, title="My title"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, STALE)
        self.assertContains(response, "q_mine")
        self.assertContains(response, 'value="My title"')
        self.assertTrue(builder_config(response)["unsaved"])
        self.assertEqual(response.context["builder_revision"], 2)
        self.form.refresh_from_db()
        self.assertEqual((self.form.title, len(self.form.draft_schema["items"])), ("Project Proposal", 2))
        # Saving again from the re-rendered page (now at the current revision) wins.
        retry = self.client.post(self.url, builder_data(response, items, title="My title"))
        self.assertEqual(retry.status_code, 302)
        self.form.refresh_from_db()
        self.assertEqual(self.form.draft_schema["items"][-1]["id"], "q_mine")

    def test_invalid_questions_are_reported_by_id_and_kept(self):
        page = self.client.get(self.url)
        items = [*sample_items(), question("q_bad", "single_choice", "No options", config={"options": []})]
        response = self.client.post(self.url, builder_data(page, items))
        self.assertEqual(response.status_code, 200)
        config = builder_config(response)
        self.assertIn("q_bad", config["errors"])
        self.assertTrue(config["unsaved"])
        self.assertContains(response, "q_bad")
        self.assertEqual(DynamicForm.objects.get(pk=self.form.pk).draft_revision, 1)

    def test_preview_retains_posted_settings_after_validation_fails(self):
        page = self.client.get(self.url)
        data = builder_data(
            page,
            draft_schema="{not json",
            max_total_upload_mb="7",
            confirmation_type="redirect",
            redirect_url="/thanks",
        )
        response = self.client.post(self.url, data)
        config = builder_config(response)
        self.assertTrue(config["unsaved"])
        settings = config["preview"]["settings"]
        self.assertEqual(settings["max_total_upload_mb"], 7)
        self.assertEqual(settings["confirmation"]["type"], "redirect")
        self.form.refresh_from_db()
        self.assertEqual(self.form.draft_revision, 1)

    def test_malformed_schema_is_refused(self):
        page = self.client.get(self.url)
        response = self.client.post(self.url, builder_data(page, draft_schema="{not json"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("__all__", builder_config(response)["errors"])

    def test_without_edit_the_posted_questions_are_ignored(self):
        publisher = grant(self.form, admin_user("Pam"), "publish")
        self.login(publisher)
        page = self.client.get(self.url)
        data = builder_data(page, [question("q_hijack")], max_responses="10")
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        self.form.refresh_from_db()
        self.assertEqual(self.form.max_responses, 10)
        self.assertEqual([item["id"] for item in self.form.draft_schema["items"]][1], "q_title")

    def test_publisher_saves_live_settings_without_the_draft_fields(self):
        form, _version = make_published_form(owner=self.owner, settings={"edit_window_hours": 12})
        self.login(grant(form, admin_user("Pia"), "publish"))
        page = self.client.get(change_url(form))
        fields = set(page.context["adminform"].form.fields)
        self.assertFalse(fields & set(SETTINGS_FIELDS))
        self.assertContains(page, "Editing window")  # the read-only summary of the draft settings
        response = self.client.post(change_url(form), builder_data(page, closed_message="Back next year"))
        self.assertEqual(response.status_code, 302)
        form.refresh_from_db()
        self.assertEqual((form.closed_message, form.draft_settings["edit_window_hours"]), ("Back next year", 12))

    def test_admin_without_capabilities_cannot_post(self):
        page = self.client.get(self.url)
        self.login(admin_user("Nell"))
        self.assertEqual(self.client.post(self.url, builder_data(page, title="Nope")).status_code, 403)


class LiveAccessTests(AdminCase):
    def test_access_change_must_keep_the_published_version_valid(self):
        settings = {"allow_save_resume": True}
        form, _version = make_published_form(owner=self.owner, access_mode="login_required", settings=settings)
        url = change_url(form)
        page = self.client.get(url)
        # The draft drops save-and-resume, but the live version still needs signed-in respondents.
        response = self.client.post(url, builder_data(page, access_mode="public", allow_save_resume=None))
        self.assertEqual(response.status_code, 200)
        errors = response.context["adminform"].form.errors["access_mode"]
        self.assertEqual(len(errors), 1)
        self.assertIn("The published version cannot run with this access.", errors[0])
        form.refresh_from_db()
        self.assertEqual(form.access_mode, "login_required")

    def test_slug_is_read_only_once_published(self):
        form, _version = make_published_form(owner=self.owner)
        page = self.client.get(change_url(form))
        self.assertNotIn("slug", page.context["adminform"].form.fields)


class AddViewTests(AdminCase):
    def test_add_registers_the_owner_and_opens_the_builder(self):
        data = {"title": "Sponsor survey", "slug": "sponsor-survey", "description": "", "access_mode": "public"}
        response = self.client.post(
            reverse("admin:dynamic_forms_dynamicform_add"), {**data, "allowed_email_domains": ""}
        )
        form = DynamicForm.objects.get(slug="sponsor-survey")
        self.assertRedirects(response, change_url(form), fetch_redirect_response=False)
        self.assertEqual(form.owner, self.owner)
        self.assertEqual(set(form_capabilities(self.owner, form)), set(CAPABILITIES))
        self.assertIn(AuditAction.FORM_CREATED, self.audit_actions(form))

    def test_add_refuses_a_taken_slug(self):
        make_form(slug="taken-slug", owner=self.owner)
        data = {"title": "Again", "slug": "taken-slug", "access_mode": "public", "allowed_email_domains": ""}
        response = self.client.post(reverse("admin:dynamic_forms_dynamicform_add"), data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(DynamicForm.objects.filter(slug="taken-slug").count(), 1)
