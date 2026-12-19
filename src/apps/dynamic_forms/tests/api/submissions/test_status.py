"""Submitting is refused by the form's CURRENT status, re-checked on every request."""

from datetime import timedelta

from django.utils import timezone

from apps.dynamic_forms.constants import LifecycleState
from apps.dynamic_forms.models import DynamicForm, DynamicFormResponse
from apps.dynamic_forms.tests.api.support import FormApiTestCase

ANSWERS = {"q_title": "Solar bikes"}


class StatusTests(FormApiTestCase):
    def test_closed_scheduled_deadline_and_archived_forms_refuse(self):
        now = timezone.now()
        cases = (
            ({"lifecycle_state": LifecycleState.CLOSED}, "form_closed"),
            ({"lifecycle_state": LifecycleState.ARCHIVED}, "form_closed"),
            ({"opens_at": now + timedelta(hours=1)}, "form_not_open"),
            ({"closes_at": now - timedelta(seconds=1)}, "form_closed"),
        )
        for changes, code in cases:
            with self.subTest(code=code, changes=changes):
                form, version = self.publish()
                DynamicForm.objects.filter(pk=form.pk).update(**changes)
                response = self.submit(form, version, ANSWERS)
                self.assertEqual(response.status_code, 409)
                self.assertEqual(response.data["code"], code)
                self.assertFalse(DynamicFormResponse.objects.filter(form=form).exists())

    def test_a_form_reset_to_draft_by_hand_is_404(self):
        form, version = self.publish()
        DynamicForm.objects.filter(pk=form.pk).update(lifecycle_state=LifecycleState.DRAFT)
        self.assertEqual(self.submit(form, version, ANSWERS).status_code, 404)

    def test_the_final_slot_is_taken_once_then_the_form_is_full(self):
        form, version = self.publish(max_responses=2)
        first = self.submit(form, version, ANSWERS)
        last = self.submit(form, version, ANSWERS)
        over = self.submit(form, version, ANSWERS)
        self.assertEqual((first.status_code, last.status_code), (201, 201))
        self.assertEqual(last.data["number"], 2)
        self.assertEqual(over.status_code, 409)
        self.assertEqual(over.data["code"], "form_full")
        self.assertEqual(DynamicFormResponse.objects.filter(form=form).count(), 2)
        form.refresh_from_db()
        self.assertEqual(form.next_number, 3)

    def test_drafts_do_not_take_capacity(self):
        from apps.dynamic_forms.tests.helpers import make_member

        form, version = self.publish(max_responses=1)
        DynamicFormResponse.objects.create(
            form=form, version=version, status="draft", member=make_member(email="d@example.com")
        )
        self.assertEqual(self.submit(form, version, ANSWERS).status_code, 201)
