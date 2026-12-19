"""Simultaneous final-slot submissions. On PostgreSQL the second request waits on the form's row lock and then sees
the form full. SQLite (local runs) has no row locks: one writer gets "database is locked" and retries, which still
exercises the re-check of capacity inside the submission's transaction. Each guest starts with an established
browser session, so a retry stays the same respondent (a retry's key is replayed only for the same principal)."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from importlib import import_module
from threading import Barrier
from time import sleep

from django.conf import settings
from django.core.cache import cache
from django.db import OperationalError, close_old_connections
from django.test import TransactionTestCase
from rest_framework.test import APIClient

from apps.dynamic_forms.models import DynamicFormResponse
from apps.dynamic_forms.tests.helpers import make_published_form, question, use_in_memory_storage

ATTEMPTS = 20


def guest_client() -> APIClient:
    store = import_module(settings.SESSION_ENGINE).SessionStore()
    store.create()
    client = APIClient()
    client.cookies[settings.SESSION_COOKIE_NAME] = store.session_key
    return client


class FinalSlotRaceTests(TransactionTestCase):
    def setUp(self):
        cache.clear()
        use_in_memory_storage(self)

    def test_only_one_of_two_simultaneous_submissions_takes_the_last_slot(self):
        form, version = make_published_form(items=[question()], max_responses=1)
        barrier = Barrier(2)

        def submit(client):
            body = {
                "version_id": str(version.pk),
                "submission_key": str(uuid.uuid4()),
                "source": {"kind": "standalone"},
                "answers": {"q_title": "Race"},
            }
            close_old_connections()
            barrier.wait(timeout=10)
            for attempt in range(ATTEMPTS):
                try:
                    response = client.post(f"/dynamic-forms/{form.slug}/responses/", body, format="json")
                    close_old_connections()
                    return response.status_code, response.data.get("code")
                except OperationalError:
                    close_old_connections()
                    if attempt == ATTEMPTS - 1:
                        raise
                    sleep(0.02)
            raise AssertionError("unreachable")

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(submit, [guest_client(), guest_client()]))

        # The winner answers 201, or 200 when SQLite made it retry after its commit (the retry is a replay).
        winner, loser = sorted(results, key=lambda result: result[0])
        self.assertIn(winner, [(201, None), (200, None)])
        self.assertEqual(loser, (409, "form_full"))
        self.assertEqual(DynamicFormResponse.objects.filter(form=form).count(), 1)
        form.refresh_from_db()
        self.assertEqual(form.next_number, 2)
