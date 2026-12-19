"""export_form() / import_form(): the design travels, nothing else does; imports are validated new drafts."""

import json

from django.core.cache import cache
from django.test import TestCase

from apps.dynamic_forms.access import form_capabilities
from apps.dynamic_forms.models import DynamicForm, DynamicFormAuditEvent
from apps.dynamic_forms.services.lifecycle import FormImportError, export_form, import_form
from apps.dynamic_forms.tests.helpers import make_admin, make_published_form, question


class PortableFormTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_admin()
        self.form, _ = make_published_form(
            slug="proposal", owner=self.admin, description="About", access_mode="login_required"
        )

    def exported(self, **changes):
        data = json.loads(json.dumps(export_form(self.form)))
        data.update(changes)
        return data

    def assert_refused(self, data, code="invalid_file", field=None):
        with self.assertRaises(FormImportError) as caught:
            import_form(data, self.admin)
        self.assertEqual(caught.exception.code, code)
        if field:
            self.assertIn(field, caught.exception.errors)
        return caught.exception

    def test_export_holds_the_design_only(self):
        data = export_form(self.form)
        self.assertEqual(data["format"], "i2g-dynamic-form")
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["schema"], self.form.draft_schema)
        settings_before = json.loads(json.dumps(self.form.draft_settings))
        data["schema"]["items"][0]["label"] = "Edited in the export"
        data["settings"]["allow_save_resume"] = True
        self.assertNotEqual(self.form.draft_schema["items"][0]["label"], "Edited in the export")
        self.assertEqual(self.form.draft_settings, settings_before)
        self.assertEqual(
            set(data),
            {
                "format",
                "version",
                "slug",
                "title",
                "description",
                "access_mode",
                "allowed_email_domains",
                "allow_standalone_page",
                "closed_message",
                "schema",
                "settings",
            },
        )

    def test_round_trip_into_a_new_draft(self):
        imported = import_form(self.exported(slug="Proposal-Copy"), self.admin)
        self.assertEqual(imported.slug, "proposal-copy")
        self.assertEqual(imported.lifecycle_state, "draft")
        self.assertIsNone(imported.published_version)
        self.assertEqual(imported.draft_schema, {"items": self.form.published_version.schema["items"]})
        self.assertEqual(imported.access_mode, "login_required")
        self.assertEqual(imported.description, "About")
        self.assertEqual(imported.owner, self.admin)
        self.assertTrue(form_capabilities(self.admin, imported))
        event = DynamicFormAuditEvent.objects.get(form=imported)
        self.assertEqual(event.action, "form_imported")

    def test_the_slug_must_be_free(self):
        error = self.assert_refused(self.exported(), code="slug_taken", field="slug")
        self.assertIn("already exists", error.message)
        self.assertEqual(DynamicForm.objects.count(), 1)

    def test_malformed_files_are_refused(self):
        self.assert_refused([])
        self.assert_refused(self.exported(format="other"), field="format")
        self.assert_refused(self.exported(version=2), field="version")
        self.assert_refused(self.exported(slug=None), field="slug")
        self.assert_refused(self.exported(slug="new", title="  "), field="title")
        self.assert_refused(self.exported(slug="new", access_mode="secret"), field="access_mode")
        self.assert_refused(self.exported(slug="new", allow_standalone_page="yes"), field="allow_standalone_page")
        self.assert_refused(self.exported(slug="new", description=5), field="description")
        self.assert_refused(self.exported(slug="new", schema={"items": "x"}))
        self.assert_refused(self.exported(slug="new", settings=[1]), field="settings")

    def test_invalid_details_and_questions_are_refused(self):
        self.assert_refused(self.exported(slug="bad slug!"), code="invalid_form", field="slug")
        bad_items = {"items": [question("q_x", "short_text", "")]}
        error = self.assert_refused(self.exported(slug="new", schema=bad_items), code="invalid_draft", field="q_x")
        self.assertIn("not valid", error.message)
        self.assertFalse(DynamicForm.objects.filter(slug="new").exists())

    def test_missing_optional_keys_take_defaults(self):
        data = {"format": "i2g-dynamic-form", "version": 1, "slug": "minimal", "title": "Minimal"}
        imported = import_form(data, self.admin)
        self.assertEqual((imported.access_mode, imported.allow_standalone_page), ("public", True))
        self.assertEqual(imported.draft_schema, {"items": []})
