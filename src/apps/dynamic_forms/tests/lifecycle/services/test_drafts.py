"""save_draft() (optimistic concurrency, validation, published version untouched) and form creation."""

from django.core.cache import cache
from django.test import TestCase

from apps.dynamic_forms.access import form_capabilities
from apps.dynamic_forms.constants import CAPABILITIES
from apps.dynamic_forms.models import DynamicFormAuditEvent
from apps.dynamic_forms.services.lifecycle import (
    DraftInvalidError,
    LifecycleError,
    StaleDraftError,
    archive,
    create_form,
    register_new_form,
    save_draft,
)
from apps.dynamic_forms.tests.helpers import make_admin, make_form, publish_form, question, sample_items

PROFILE_NAME = question(
    "q_name",
    "full_name",
    "Your name",
    source="member_profile",
    account={"profile_field": "full_name", "allow_inline_edit": True},
)


class SaveDraftTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_admin()
        self.form = make_form(owner=self.admin)

    def save(self, items, settings=None, *, revision=None, **kwargs):
        return save_draft(
            self.form,
            items=items,
            settings=settings or {},
            expected_revision=self.form.draft_revision if revision is None else revision,
            actor=self.admin,
            **kwargs,
        )

    def test_a_save_stores_normalized_items_and_bumps_the_revision(self):
        form = self.save([question("q_title", "short_text", "Project title")])
        self.assertIs(form, self.form)
        self.assertEqual(form.draft_revision, 2)
        self.assertEqual(form.draft_schema["items"][0]["config"]["max_length"], 300)
        self.assertEqual(form.draft_settings["confirmation"]["type"], "message")
        self.assertEqual(form.updated_by, self.admin)
        event = DynamicFormAuditEvent.objects.get(form=form, action="form_updated")
        self.assertEqual(event.details, {"revision": 2, "items": 1})

    def test_a_stale_revision_never_replaces_a_newer_save(self):
        loaded = self.form.draft_revision
        self.save(sample_items())
        with self.assertRaises(StaleDraftError) as caught:
            self.save([question("q_other", "short_text", "Other")], revision=loaded)
        self.assertEqual(caught.exception.current_revision, 2)
        self.assertEqual(caught.exception.code, "stale_draft")
        self.form.refresh_from_db()
        self.assertNotIn("q_other", [item["id"] for item in self.form.draft_schema["items"]])

    def test_invalid_items_and_settings_are_refused_with_keyed_errors(self):
        with self.assertRaises(DraftInvalidError) as items_error:
            self.save([question("q_title", "short_text", "")])
        self.assertEqual(items_error.exception.scope, "items")
        self.assertIn("q_title", items_error.exception.errors)
        with self.assertRaises(DraftInvalidError) as settings_error:
            self.save(sample_items(), {"submission_limit": {"mode": "one_per_account"}})
        self.assertEqual(settings_error.exception.scope, "settings")
        self.assertIn("submission_limit", settings_error.exception.errors)
        self.form.refresh_from_db()
        self.assertEqual(self.form.draft_revision, 1)

    def test_account_fields_follow_the_access_mode_being_saved(self):
        with self.assertRaises(DraftInvalidError):
            self.save([PROFILE_NAME])
        settings = {"submission_limit": {"mode": "one_per_account"}}
        form = self.save([PROFILE_NAME], settings, access_mode="login_required")
        self.assertEqual(form.draft_settings["submission_limit"]["mode"], "one_per_account")

    def test_a_draft_save_never_touches_the_published_version(self):
        version = publish_form(self.form, self.admin)
        self.save([question("q_new", "short_text", "New question")])
        self.form.refresh_from_db()
        self.assertEqual(self.form.published_version, version)
        version.refresh_from_db()
        self.assertNotIn("q_new", [item["id"] for item in version.schema["items"]])

    def test_an_archived_form_is_read_only(self):
        archive(self.form, self.admin)
        with self.assertRaises(LifecycleError) as caught:
            self.save(sample_items())
        self.assertEqual(caught.exception.code, "archived")

    def test_missing_items_and_settings_mean_empty(self):
        form = save_draft(self.form, items=None, settings=None, expected_revision=1, actor=self.admin)
        self.assertEqual(form.draft_schema, {"items": []})


class CreateFormTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_admin()

    def test_the_creator_owns_the_form_with_every_capability(self):
        form = create_form(actor=self.admin, slug="New-Form", title="New form", description="About")
        self.assertEqual(form.slug, "new-form")
        self.assertEqual((form.owner, form.created_by, form.updated_by), (self.admin, self.admin, self.admin))
        self.assertEqual(form_capabilities(self.admin, form), frozenset(CAPABILITIES))
        event = DynamicFormAuditEvent.objects.get(form=form)
        self.assertEqual((event.action, event.details), ("form_created", {"slug": "new-form"}))

    def test_register_new_form_keeps_an_existing_owner(self):
        other = make_admin(email="other@example.com")
        form = make_form(owner=other)
        register_new_form(form, self.admin)
        form.refresh_from_db()
        self.assertEqual(form.owner, other)
        self.assertEqual(form_capabilities(self.admin, form), frozenset(CAPABILITIES))

    def test_without_an_actor_nobody_is_granted(self):
        form = make_form()
        register_new_form(form, None)
        self.assertEqual(DynamicFormAuditEvent.objects.get(form=form).actor_label, "Operator (management command)")
