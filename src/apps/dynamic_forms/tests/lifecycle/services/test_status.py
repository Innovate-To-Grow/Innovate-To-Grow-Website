"""effective_status(): the stored state, the schedule and the response cap combined."""

from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.dynamic_forms.models import DynamicFormResponse
from apps.dynamic_forms.services.lifecycle import close, count_submitted, effective_status
from apps.dynamic_forms.tests.helpers import make_form, make_published_form


class EffectiveStatusTests(TestCase):
    def setUp(self):
        cache.clear()
        self.now = timezone.now()
        self.form, self.version = make_published_form()

    def status(self, form=None, **kwargs):
        availability = effective_status(form or self.form, now=self.now, **kwargs)
        return availability.status, availability.reason

    def submit(self, count):
        for number in range(1, count + 1):
            DynamicFormResponse.objects.create(form=self.form, version=self.version, status="submitted", number=number)

    def test_a_draft_was_never_published(self):
        availability = effective_status(make_form())
        self.assertEqual((availability.status, availability.reason), ("draft", "unpublished"))
        self.assertEqual(availability.label, "Draft")
        self.assertFalse(availability.is_open)

    def test_a_published_form_is_open(self):
        availability = effective_status(self.form, now=self.now)
        self.assertEqual((availability.status, availability.reason), ("open", ""))
        self.assertTrue(availability.is_open)
        self.assertEqual(availability.label, "Open")

    def test_before_the_opening_time_it_is_scheduled(self):
        self.form.opens_at = self.now + timedelta(minutes=1)
        availability = effective_status(self.form, now=self.now)
        self.assertEqual((availability.status, availability.reason), ("scheduled", "not_open"))
        self.assertEqual(availability.opens_at, self.form.opens_at)
        self.form.opens_at = self.now
        self.assertEqual(self.status(), ("open", ""))

    def test_at_the_closing_time_it_closes(self):
        self.form.closes_at = self.now
        self.assertEqual(self.status(), ("closed", "deadline"))
        self.form.closes_at = self.now + timedelta(seconds=1)
        self.assertEqual(self.status(), ("open", ""))

    def test_the_response_cap_closes_it(self):
        self.form.max_responses = 2
        self.submit(1)
        DynamicFormResponse.objects.create(form=self.form, version=self.version, status="draft")
        self.assertEqual(count_submitted(self.form), 1)
        self.assertEqual(self.status(), ("open", ""))
        DynamicFormResponse.objects.create(form=self.form, version=self.version, status="submitted", number=2)
        self.assertEqual(self.status(), ("closed", "capacity"))
        self.assertEqual(self.status(submitted_count=1), ("open", ""))

    def test_a_manual_close_wins_over_the_schedule(self):
        close(self.form, None)
        self.form.opens_at = self.now + timedelta(days=1)
        self.assertEqual(self.status(), ("closed", "manual"))

    def test_archived_wins_over_everything(self):
        self.form.lifecycle_state = "archived"
        self.form.closes_at = self.now - timedelta(days=1)
        self.assertEqual(self.status(), ("archived", "archived"))
        draft = make_form(lifecycle_state="archived")
        self.assertEqual(self.status(draft), ("archived", "archived"))

    def test_a_draft_state_with_a_version_is_still_unpublished(self):
        self.form.lifecycle_state = "draft"
        self.assertEqual(self.status(), ("draft", "unpublished"))

    def test_the_deadline_is_checked_before_the_cap(self):
        self.form.closes_at = self.now - timedelta(seconds=1)
        self.form.max_responses = 1
        self.assertEqual(self.status(submitted_count=5), ("closed", "deadline"))

    def test_without_a_cap_nothing_is_counted(self):
        with self.assertNumQueries(0):
            self.assertEqual(self.status(), ("open", ""))
