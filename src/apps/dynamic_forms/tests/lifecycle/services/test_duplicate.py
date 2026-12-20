"""duplicate_form(): a new independent draft with the design only."""

from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.dynamic_forms.access import form_capabilities
from apps.dynamic_forms.constants import CAPABILITIES
from apps.dynamic_forms.models import (
    DynamicFormAuditEvent,
    DynamicFormExport,
    DynamicFormGrant,
    DynamicFormResponse,
    DynamicFormVersion,
)
from apps.dynamic_forms.services.lifecycle import duplicate_form
from apps.dynamic_forms.services.lifecycle.duplicate import copy_slug, copy_title
from apps.dynamic_forms.tests.helpers import make_admin, make_form, make_published_form


class DuplicateFormTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_admin()
        self.copier = make_admin(email="copier@example.com")
        self.form, self.version = make_published_form(
            slug="proposal",
            owner=self.owner,
            description="About the program",
            access_mode="restricted",
            allowed_email_domains=["ucmerced.edu"],
            closed_message="See you next year.",
            max_responses=50,
            opens_at=timezone.now() - timedelta(days=1),
        )
        DynamicFormResponse.objects.create(form=self.form, version=self.version, status="submitted", number=1)
        DynamicFormExport.objects.create(form=self.form, format="csv", scope="all")

    def test_the_copy_is_a_new_draft_with_the_design_only(self):
        duplicate = duplicate_form(self.form, self.copier)
        self.assertNotEqual(duplicate.pk, self.form.pk)
        self.assertEqual(duplicate.slug, "proposal-copy")
        self.assertEqual(duplicate.title, "Project Proposal (Copy)")
        self.assertEqual(duplicate.lifecycle_state, "draft")
        self.assertIsNone(duplicate.published_version)
        self.assertIsNone(duplicate.opens_at)
        self.assertIsNone(duplicate.first_published_at)
        self.assertEqual(duplicate.draft_revision, 1)
        self.assertEqual(duplicate.next_number, 1)
        self.assertEqual(duplicate.draft_schema, self.form.draft_schema)
        self.assertEqual(duplicate.description, "About the program")
        self.assertEqual(duplicate.access_mode, "restricted")
        self.assertEqual(duplicate.allowed_email_domains, ["ucmerced.edu"])
        self.assertEqual((duplicate.closed_message, duplicate.max_responses), ("See you next year.", 50))
        self.assertEqual((duplicate.owner, duplicate.created_by), (self.copier, self.copier))
        for model in (DynamicFormResponse, DynamicFormExport, DynamicFormVersion):
            self.assertFalse(model.objects.filter(form=duplicate).exists())

    def test_only_the_duplicator_is_granted_on_the_copy(self):
        duplicate = duplicate_form(self.form, self.copier)
        self.assertEqual(form_capabilities(self.copier, duplicate), frozenset(CAPABILITIES))
        members = DynamicFormGrant.objects.filter(form=duplicate).values_list("member", flat=True)
        self.assertEqual(list(members), [self.copier.pk])
        event = DynamicFormAuditEvent.objects.get(form=duplicate)
        self.assertEqual(event.action, "form_duplicated")
        self.assertEqual(event.target_ref, self.form.pk)

    def test_editing_the_copy_leaves_the_source_alone(self):
        duplicate = duplicate_form(self.form, self.copier)
        duplicate.draft_schema["items"][0]["label"] = "Changed"
        duplicate.save()
        self.form.refresh_from_db()
        self.assertNotEqual(self.form.draft_schema["items"][0]["label"], "Changed")

    def test_copy_slugs_and_titles_stay_unique_and_within_limits(self):
        duplicate_form(self.form, self.copier)
        self.assertEqual(copy_slug("proposal"), "proposal-copy-2")
        make_form(slug="proposal-copy-2")
        self.assertEqual(duplicate_form(self.form, None).slug, "proposal-copy-3")
        self.assertEqual(copy_slug("a" * 80), "a" * 75 + "-copy")
        self.assertEqual(len(copy_title("T" * 200)), 200)
        self.assertTrue(copy_title("T" * 200).endswith(" (Copy)"))
