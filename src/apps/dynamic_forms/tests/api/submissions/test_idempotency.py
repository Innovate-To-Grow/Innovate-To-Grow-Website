"""``submission_key`` makes retries safe: the same principal gets the same response back, anyone else a 409."""

import uuid

from rest_framework.test import APIClient

from apps.dynamic_forms.models import DynamicForm, DynamicFormResponse
from apps.dynamic_forms.tests.api.support import FormApiTestCase
from apps.dynamic_forms.tests.helpers import make_member

ANSWERS = {"q_title": "Solar bikes"}


class IdempotencyTests(FormApiTestCase):
    def test_a_retry_replays_the_stored_response(self):
        form, version = self.publish(max_responses=1)
        key = uuid.uuid4()
        first = self.submit(form, version, ANSWERS, key=key)
        retry = self.submit(form, version, {"q_title": "Changed in the retry"}, key=key)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(retry.data, first.data)
        self.assertEqual(DynamicFormResponse.objects.count(), 1)
        form.refresh_from_db()
        self.assertEqual(form.next_number, 2)

    def test_a_retry_after_the_form_closed_still_replays(self):
        form, version = self.publish()
        key = uuid.uuid4()
        self.submit(form, version, ANSWERS, key=key)
        DynamicForm.objects.filter(pk=form.pk).update(lifecycle_state="closed")
        self.assertEqual(self.submit(form, version, ANSWERS, key=key).status_code, 200)

    def test_another_guest_reusing_a_key_gets_a_conflict(self):
        form, version = self.publish()
        key = uuid.uuid4()
        self.submit(form, version, ANSWERS, key=key)
        response = self.submit(form, version, ANSWERS, key=key, client=APIClient())
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "submission_conflict")
        self.assertNotIn("id", response.data)

    def test_members_replay_across_browser_sessions_on_member_forms(self):
        form, version = self.publish(access_mode="login_required")
        member = make_member(email="m@example.com")
        key = uuid.uuid4()
        self.client.force_authenticate(member)
        first = self.submit(form, version, ANSWERS, key=key)
        other_browser = APIClient()
        other_browser.force_authenticate(member)
        retry = self.submit(form, version, ANSWERS, key=key, client=other_browser)
        self.assertEqual((first.status_code, retry.status_code), (201, 200))
        intruder = APIClient()
        intruder.force_authenticate(make_member(email="x@example.com"))
        self.assertEqual(self.submit(form, version, ANSWERS, key=key, client=intruder).status_code, 409)

    def test_the_same_key_on_another_form_is_independent(self):
        first_form, first_version = self.publish()
        second_form, second_version = self.publish()
        key = uuid.uuid4()
        self.assertEqual(self.submit(first_form, first_version, ANSWERS, key=key).status_code, 201)
        self.assertEqual(self.submit(second_form, second_version, ANSWERS, key=key).status_code, 201)
