"""publish() and schedule(): immutable versions, compatibility checks, the closed state and audit rows."""

from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.dynamic_forms.models import DynamicFormAuditEvent, DynamicFormVersion
from apps.dynamic_forms.services.lifecycle import (
    DraftInvalidError,
    LifecycleError,
    StaleDraftError,
    archive,
    close,
    effective_status,
    publish,
    save_draft,
    schedule,
)
from apps.dynamic_forms.tests.helpers import layout, make_admin, make_form, question, sample_items


class PublishTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_admin()
        self.form = make_form(owner=self.admin)

    def publish(self, **kwargs):
        return publish(self.form, self.admin, expected_revision=self.form.draft_revision, **kwargs)

    def audit_actions(self):
        events = DynamicFormAuditEvent.objects.filter(form=self.form).order_by("created_at")
        return list(events.values_list("action", flat=True))

    def edit(self, items, settings=None):
        save_draft(
            self.form,
            items=items,
            settings=settings or {},
            expected_revision=self.form.draft_revision,
            actor=self.admin,
        )

    def test_the_first_publish_creates_version_one(self):
        version = self.publish()
        self.form.refresh_from_db()
        self.assertEqual(version.number, 1)
        self.assertEqual(self.form.published_version, version)
        self.assertEqual(self.form.lifecycle_state, "published")
        self.assertIsNotNone(self.form.first_published_at)
        self.assertEqual(version.published_by, self.admin)
        self.assertEqual([item["id"] for item in version.schema["items"]], [item["id"] for item in sample_items()])
        self.assertEqual(version.settings["submission_limit"], {"mode": "multiple", "field_id": None})
        self.assertEqual(len(version.schema_digest), 64)
        event = DynamicFormAuditEvent.objects.get(form=self.form, action="form_published")
        self.assertEqual(event.target_ref, version.pk)
        self.assertEqual(event.details, {"version": 1, "new_version": True, "state": "published"})

    def test_publishing_unchanged_content_keeps_the_version(self):
        first = self.publish()
        again = self.publish()
        self.assertEqual(first, again)
        self.assertEqual(DynamicFormVersion.objects.filter(form=self.form).count(), 1)
        self.assertEqual(self.audit_actions(), ["form_published", "form_published"])

    def test_a_changed_draft_becomes_a_new_version_and_the_old_one_is_kept(self):
        first = self.publish()
        self.edit([*sample_items(), question("q_budget", "number", "Budget")])
        self.form.refresh_from_db()
        self.assertEqual(self.form.published_version, first)
        second = self.publish()
        self.assertEqual(second.number, 2)
        first.refresh_from_db()
        self.assertEqual(len(first.schema["items"]), len(sample_items()))

    def test_a_settings_change_alone_is_a_new_version(self):
        self.publish()
        self.edit(sample_items(), {"confirmation": {"type": "message", "message": "Thanks!"}})
        self.assertEqual(self.publish().number, 2)

    def test_a_retired_id_cannot_return_as_an_incompatible_question(self):
        self.publish()
        items = [item for item in sample_items() if item["id"] != "q_title"]
        self.edit(items)
        self.publish()
        with self.assertRaises(DraftInvalidError) as caught:
            self.edit([*items, question("q_title", "number", "Title as a number")])
        self.assertEqual(caught.exception.scope, "items")
        self.assertIn("q_title", caught.exception.errors)

    def test_a_stale_revision_is_refused(self):
        with self.assertRaises(StaleDraftError) as caught:
            publish(self.form, self.admin, expected_revision=self.form.draft_revision + 1)
        self.assertEqual(caught.exception.current_revision, self.form.draft_revision)
        self.assertFalse(DynamicFormVersion.objects.filter(form=self.form).exists())

    def test_a_form_without_questions_cannot_be_published(self):
        self.form.draft_schema = {"items": [layout()]}
        self.form.save()
        with self.assertRaises(DraftInvalidError) as caught:
            self.publish()
        self.assertEqual(caught.exception.errors, {"__all__": ["Add at least one question before publishing."]})

    def test_an_invalid_stored_draft_is_refused(self):
        self.form.draft_schema = {"items": [question("q_bad", "no_such_type", "Broken")]}
        self.form.save()
        with self.assertRaises(DraftInvalidError):
            self.publish()
        self.form.refresh_from_db()
        self.assertEqual(self.form.lifecycle_state, "draft")

    def test_form_settings_are_checked(self):
        self.form.closes_at = timezone.now() - timedelta(minutes=1)
        self.form.save()
        with self.assertRaises(LifecycleError) as caught:
            self.publish()
        self.assertEqual(caught.exception.code, "invalid_form")
        self.assertIn("closes_at", caught.exception.errors)

    def test_an_archived_form_cannot_be_published(self):
        archive(self.form, self.admin)
        with self.assertRaises(LifecycleError) as caught:
            self.publish()
        self.assertEqual(caught.exception.code, "archived")

    def test_publishing_a_closed_form_keeps_it_closed(self):
        self.publish()
        close(self.form, self.admin)
        self.edit([*sample_items(), question("q_more", "short_text", "More")])
        version = self.publish()
        self.form.refresh_from_db()
        self.assertEqual(self.form.lifecycle_state, "closed")
        self.assertEqual(self.form.published_version, version)


class ScheduleTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_admin()
        self.form = make_form(owner=self.admin)

    def test_scheduling_publishes_with_a_future_opening_time(self):
        opens = timezone.now() + timedelta(days=1)
        closes = opens + timedelta(days=7)
        version = schedule(
            self.form, self.admin, opens_at=opens, closes_at=closes, expected_revision=self.form.draft_revision
        )
        self.form.refresh_from_db()
        self.assertEqual((self.form.opens_at, self.form.closes_at), (opens, closes))
        self.assertEqual(self.form.published_version, version)
        self.assertTrue(DynamicFormAuditEvent.objects.filter(form=self.form, action="form_scheduled").exists())

    def test_the_opening_time_must_be_in_the_future_and_before_closing(self):
        now = timezone.now()
        with self.assertRaises(LifecycleError):
            schedule(self.form, self.admin, opens_at=now - timedelta(minutes=1), expected_revision=1)
        with self.assertRaises(LifecycleError):
            schedule(self.form, self.admin, opens_at=None, expected_revision=1)
        with self.assertRaises(LifecycleError) as caught:
            later, sooner = now + timedelta(days=2), now + timedelta(days=1)
            schedule(self.form, self.admin, opens_at=later, closes_at=sooner, expected_revision=1)
        self.assertIn("closes_at", caught.exception.errors)
        self.form.refresh_from_db()
        self.assertIsNone(self.form.opens_at)

    def test_a_failed_publish_rolls_the_schedule_back(self):
        opens = timezone.now() + timedelta(days=1)
        with self.assertRaises(StaleDraftError):
            schedule(self.form, self.admin, opens_at=opens, expected_revision=99)
        self.form.refresh_from_db()
        self.assertIsNone(self.form.opens_at)

    def test_scheduling_a_closed_form_reopens_it_at_the_opening_time(self):
        publish(self.form, self.admin, expected_revision=self.form.draft_revision)
        close(self.form, self.admin)
        opens = timezone.now() + timedelta(days=1)
        schedule(self.form, self.admin, opens_at=opens, expected_revision=self.form.draft_revision)
        self.assertEqual((self.form.lifecycle_state, self.form.closed_at), ("published", None))
        self.assertEqual(effective_status(self.form).status, "scheduled")
        self.assertEqual(effective_status(self.form, now=opens).status, "open")
        events = DynamicFormAuditEvent.objects.filter(form=self.form)
        self.assertEqual(events.get(action="form_reopened").details, {"scheduled": True})
        self.assertEqual(events.get(action="form_scheduled").details["state"], "published")

    def test_a_failed_schedule_leaves_a_closed_form_closed(self):
        publish(self.form, self.admin, expected_revision=self.form.draft_revision)
        close(self.form, self.admin)
        with self.assertRaises(StaleDraftError):
            schedule(self.form, self.admin, opens_at=timezone.now() + timedelta(days=1), expected_revision=99)
        self.form.refresh_from_db()
        self.assertEqual(self.form.lifecycle_state, "closed")
        self.assertFalse(DynamicFormAuditEvent.objects.filter(form=self.form, action="form_reopened").exists())
