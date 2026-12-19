"""close / reopen / archive / unarchive: allowed states, timestamps and audit rows."""

from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.dynamic_forms.models import DynamicFormAuditEvent
from apps.dynamic_forms.services.lifecycle import LifecycleError, archive, close, reopen, unarchive
from apps.dynamic_forms.tests.helpers import make_admin, make_form, publish_form


class TransitionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_admin()
        self.form = make_form(owner=self.admin)

    def last_audit(self):
        return DynamicFormAuditEvent.objects.filter(form=self.form).order_by("-created_at").first()

    def test_close_and_reopen_a_published_form(self):
        publish_form(self.form, self.admin)
        closed = close(self.form, self.admin)
        self.assertEqual(closed.lifecycle_state, "closed")
        self.assertIsNotNone(self.form.closed_at)
        self.assertEqual(self.last_audit().action, "form_closed")
        self.assertEqual(self.last_audit().actor, self.admin)
        reopen(self.form, self.admin)
        self.assertEqual(self.form.lifecycle_state, "published")
        self.assertIsNone(self.form.closed_at)
        self.assertEqual(self.last_audit().action, "form_reopened")

    def test_only_a_published_form_can_be_closed(self):
        with self.assertRaises(LifecycleError) as caught:
            close(self.form, self.admin)
        self.assertEqual(caught.exception.code, "not_published")
        publish_form(self.form, self.admin)
        close(self.form, self.admin)
        with self.assertRaises(LifecycleError):
            close(self.form, self.admin)

    def test_only_a_closed_form_can_be_reopened(self):
        publish_form(self.form, self.admin)
        with self.assertRaises(LifecycleError) as caught:
            reopen(self.form, self.admin)
        self.assertEqual(caught.exception.code, "not_closed")

    def test_reopening_is_refused_once_the_closing_time_passed(self):
        publish_form(self.form, self.admin)
        close(self.form, self.admin)
        self.form.closes_at = timezone.now() - timedelta(minutes=1)
        self.form.save(update_fields=["closes_at"])
        with self.assertRaises(LifecycleError) as caught:
            reopen(self.form, self.admin)
        self.assertEqual(caught.exception.code, "deadline_passed")
        self.assertIn("closing time has passed", caught.exception.message)
        self.form.closes_at = None
        self.form.save(update_fields=["closes_at"])
        reopen(self.form, self.admin)
        self.assertEqual(self.form.lifecycle_state, "published")

    def test_archive_and_unarchive_a_published_form(self):
        publish_form(self.form, self.admin)
        archive(self.form, self.admin)
        self.assertEqual(self.form.lifecycle_state, "archived")
        self.assertIsNotNone(self.form.archived_at)
        self.assertEqual(self.last_audit().details, {"previous_state": "published"})
        with self.assertRaises(LifecycleError):
            archive(self.form, self.admin)
        unarchive(self.form, self.admin)
        self.assertEqual(self.form.lifecycle_state, "closed")
        self.assertIsNotNone(self.form.closed_at)
        self.assertIsNone(self.form.archived_at)
        self.assertEqual(self.last_audit().action, "form_unarchived")

    def test_an_unpublished_form_unarchives_to_a_draft(self):
        archive(self.form, self.admin)
        unarchive(self.form, self.admin)
        self.assertEqual(self.form.lifecycle_state, "draft")
        with self.assertRaises(LifecycleError) as caught:
            unarchive(self.form, self.admin)
        self.assertEqual(caught.exception.code, "not_archived")

    def test_a_closed_form_keeps_its_close_time_through_archiving(self):
        publish_form(self.form, self.admin)
        close(self.form, self.admin)
        closed_at = self.form.closed_at
        archive(self.form, self.admin)
        unarchive(self.form, self.admin)
        self.assertEqual(self.form.closed_at, closed_at)
