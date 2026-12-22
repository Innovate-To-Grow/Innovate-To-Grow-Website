"""Simultaneous submissions on PostgreSQL: capacity, numbering, submission limits and idempotency hold under a race."""

import uuid
from collections import Counter

from rest_framework.test import APIClient

from apps.dynamic_forms.constants import ResponseStatus
from apps.dynamic_forms.models import DynamicFormResponse
from apps.dynamic_forms.tests.api.support import email_question
from apps.dynamic_forms.tests.helpers import make_member, question

from .support import THREADS, PostgresRaceTestCase, guest_client, new_session_key, outcome, race

ANSWERS = {"q_title": "Race"}


class SubmitRaceTests(PostgresRaceTestCase):
    def submitted(self, form):
        return DynamicFormResponse.objects.filter(form=form, status=ResponseStatus.SUBMITTED)

    def assert_numbers(self, form, count):
        numbers = sorted(self.submitted(form).values_list("number", flat=True))
        self.assertEqual(numbers, list(range(1, count + 1)))
        form.refresh_from_db()
        self.assertEqual(form.next_number, count + 1)

    def test_every_simultaneous_submission_gets_its_own_number(self):
        form, version = self.publish([question()])
        calls = [self.submit_call(form, version, ANSWERS, guest_client()) for _ in range(THREADS)]
        results = race(calls)
        self.assertEqual(Counter(map(outcome, results)), {(201, None): THREADS})
        self.assertEqual(len({result.data["id"] for result in results}), THREADS)
        self.assert_numbers(form, THREADS)

    def test_only_one_of_many_simultaneous_submissions_takes_the_final_slot(self):
        form, version = self.publish([question()], max_responses=3)
        for _ in range(2):
            first = guest_client()
            self.assertEqual(outcome(self.submit_call(form, version, ANSWERS, first)()), (201, None))
        calls = [self.submit_call(form, version, ANSWERS, guest_client()) for _ in range(THREADS)]
        results = Counter(map(outcome, race(calls)))
        self.assertEqual(results, {(201, None): 1, (409, "form_full"): THREADS - 1})
        self.assertEqual(self.submitted(form).count(), 3)
        self.assert_numbers(form, 3)

    def test_one_per_account_admits_one_of_many_simultaneous_submissions(self):
        settings = {"submission_limit": {"mode": "one_per_account", "field_id": None}}
        form, version = self.publish([question()], access_mode="login_required", settings=settings)
        member = make_member(email="kim@example.com")
        clients = []
        for _ in range(THREADS):
            client = APIClient()
            client.force_authenticate(member)
            clients.append(client)
        results = Counter(map(outcome, race([self.submit_call(form, version, ANSWERS, c) for c in clients])))
        self.assertEqual(results, {(201, None): 1, (409, "already_submitted"): THREADS - 1})
        self.assertEqual(self.submitted(form).filter(limit_key=f"member:{member.pk}").count(), 1)
        self.assert_numbers(form, 1)

    def test_one_per_email_admits_one_of_many_simultaneous_submissions(self):
        settings = {"submission_limit": {"mode": "one_per_email", "field_id": "q_email"}}
        form, version = self.publish([email_question(required=True)], settings=settings)
        calls = []
        for index in range(4):
            client = guest_client()
            destination = "Team@Example.com" if index % 2 else "team@example.com"
            answer = self.verified_answer(form, version, "q_email", destination, client=client)
            calls.append(self.submit_call(form, version, {"q_email": answer}, client))
        results = Counter(map(outcome, race(calls)))
        self.assertEqual(results, {(201, None): 1, (409, "already_submitted"): 3})
        self.assertEqual(self.submitted(form).count(), 1)
        self.assert_numbers(form, 1)

    def test_simultaneous_retries_of_one_key_store_one_response(self):
        form, version = self.publish([question()])
        session_key = new_session_key()
        key = uuid.uuid4()
        clients = [guest_client(session_key) for _ in range(THREADS)]
        results = race([self.submit_call(form, version, ANSWERS, client, key=key) for client in clients])
        self.assertEqual(Counter(map(outcome, results)), {(201, None): 1, (200, None): THREADS - 1})
        self.assertEqual({result.data["id"] for result in results}, {str(self.submitted(form).get().pk)})
        self.assert_numbers(form, 1)

    def test_one_key_raced_by_different_guests_has_one_owner(self):
        form, version = self.publish([question()])
        key = uuid.uuid4()
        calls = [self.submit_call(form, version, ANSWERS, guest_client(), key=key) for _ in range(THREADS)]
        results = Counter(map(outcome, race(calls)))
        self.assertEqual(results, {(201, None): 1, (409, "submission_conflict"): THREADS - 1})
        self.assert_numbers(form, 1)
