"""The dynamic forms models: immutability, uniqueness rules and PII-free string forms."""

import uuid

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.dynamic_forms.models import (
    DynamicFormAuditEvent,
    DynamicFormExport,
    DynamicFormGrant,
    DynamicFormResponse,
    DynamicFormResponseRevision,
    DynamicFormUpload,
    DynamicFormVersion,
)
from apps.dynamic_forms.tests.helpers import make_admin, make_form, make_member, make_published_form


class ModelTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.member = make_member(email="respondent@example.com", first_name="Jane", last_name="Doe")
        self.form, self.version = make_published_form(title="Project Proposal")

    def response(self, **kwargs):
        defaults = {"form": self.form, "version": self.version, "status": "submitted"}
        defaults.update(kwargs)
        return DynamicFormResponse.objects.create(**defaults)

    def assert_integrity_error(self, **kwargs):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.response(**kwargs)


class VersionImmutabilityTests(ModelTestCase):
    def test_an_existing_version_refuses_updates(self):
        self.version.schema = {"items": []}
        with self.assertRaises(ValueError):
            self.version.save()
        self.version.refresh_from_db()
        self.assertTrue(self.version.schema["items"])

    def test_an_explicit_update_is_possible_for_maintenance(self):
        self.version._allow_update = True
        self.version.save(update_fields=["updated_at"])

    def test_version_numbers_are_unique_per_form(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            DynamicFormVersion.objects.create(form=self.form, number=self.version.number, schema_digest="x" * 64)


class ResponseConstraintTests(ModelTestCase):
    def test_numbers_are_unique_per_form_but_drafts_have_none(self):
        self.response(number=1)
        self.response(status="draft", member=self.member)
        self.response(number=None)
        self.assert_integrity_error(number=1)

    def test_submission_keys_are_unique_per_form(self):
        key = uuid.uuid4()
        self.response(number=1, submission_key=key)
        self.assert_integrity_error(number=2, submission_key=key)
        other_form, other_version = make_published_form()
        DynamicFormResponse.objects.create(
            form=other_form, version=other_version, status="submitted", number=1, submission_key=key
        )

    def test_limit_keys_bind_submitted_responses_only(self):
        self.response(number=1, limit_key="member:abc")
        self.response(status="draft", limit_key="member:abc", member=self.member)
        self.assert_integrity_error(number=2, limit_key="member:abc")

    def test_one_draft_per_member_and_form(self):
        self.response(status="draft", member=self.member)
        self.assert_integrity_error(status="draft", member=self.member)
        self.response(number=1, member=self.member)

    def test_deleting_the_member_keeps_the_response(self):
        response = self.response(number=1, member=self.member, member_ref=self.member.pk)
        self.member.delete()
        response.refresh_from_db()
        self.assertIsNone(response.member_id)
        self.assertIsNotNone(response.member_ref)


class GrantAndAuditTests(ModelTestCase):
    def test_one_grant_per_member_and_form(self):
        admin = make_admin()
        DynamicFormGrant.objects.create(form=self.form, member=admin, capabilities=["edit"])
        with self.assertRaises(IntegrityError), transaction.atomic():
            DynamicFormGrant.objects.create(form=self.form, member=admin, capabilities=["publish"])

    def test_audit_events_are_append_only(self):
        event = DynamicFormAuditEvent.objects.create(action="form_closed", form=self.form, form_ref=self.form.pk)
        event.details = {"changed": True}
        with self.assertRaises(ValueError):
            event.save()


class StringFormTests(ModelTestCase):
    def test_string_forms_carry_no_personal_data(self):
        response = self.response(number=7, member=self.member, respondent_label="Jane Doe")
        draft = self.response(status="draft", member=self.member)
        revision = DynamicFormResponseRevision.objects.create(
            response=response, number=1, version=self.version, answers={}, editor_kind="admin"
        )
        upload = DynamicFormUpload(
            form=self.form, version=self.version, field_id="q_file", original_name="Jane-Doe-CV.pdf", size=1
        )
        export = DynamicFormExport(form=self.form, format="csv", scope="all")
        grant = DynamicFormGrant(form=self.form, member=self.member)
        audit = DynamicFormAuditEvent(action="export_requested")
        self.assertEqual(str(self.form), "Project Proposal")
        self.assertEqual(str(self.version), f"Version {self.version.number}")
        self.assertEqual(str(response), "Response #7")
        self.assertEqual(str(draft), "Response #draft")
        self.assertEqual(str(revision), "Revision 1")
        self.assertEqual(str(upload), f"Upload {str(upload.pk)[:8]}")
        self.assertEqual(str(export), f"Export csv {str(export.pk)[:8]}")
        self.assertTrue(str(grant).startswith("Grant "))
        self.assertTrue(str(audit).startswith("Export requested ("))
        for value in (response, draft, revision, upload, export, grant, audit):
            self.assertNotIn("Jane", str(value))
            self.assertNotIn("@", str(value))

    def test_a_new_form_is_a_public_draft(self):
        form = make_form()
        self.assertEqual(form.lifecycle_state, "draft")
        self.assertEqual(form.access_mode, "public")
        self.assertEqual(form.draft_revision, 1)
        self.assertEqual(form.next_number, 1)
        self.assertTrue(form.allow_standalone_page)
        self.assertIsNone(form.published_version)
