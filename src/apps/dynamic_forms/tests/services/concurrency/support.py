"""Real races on PostgreSQL: N threads, each on its own database connection, released together by a barrier.

These tests only run on PostgreSQL (the CI unit job). SQLite has no row locks and serializes writers with
"database is locked" errors, so a race there proves nothing about the locks and unique indexes under test.
"""

import unittest
from concurrent.futures import ThreadPoolExecutor
from importlib import import_module
from threading import Barrier

from django.conf import settings
from django.core.cache import cache
from django.db import connection, connections
from django.test import TransactionTestCase
from rest_framework.test import APIClient

from apps.dynamic_forms.tests.api.support import FormApiTestCase
from apps.dynamic_forms.tests.helpers import make_published_form, use_in_memory_storage

THREADS = 8
BARRIER_TIMEOUT = 30


def new_session_key() -> str:
    store = import_module(settings.SESSION_ENGINE).SessionStore()
    store.create()
    return store.session_key


def guest_client(session_key: str | None = None) -> APIClient:
    """A guest with an established browser session (``session_key`` shares one session between clients)."""
    client = APIClient()
    client.cookies[settings.SESSION_COOKIE_NAME] = session_key or new_session_key()
    return client


def race(calls) -> list:
    """Run every zero-argument callable in ``calls`` at once, each in its own thread; their results, in order.

    Each thread waits on a shared barrier before calling, and closes its own database connection afterwards so
    the test database can be flushed and dropped.
    """
    barrier = Barrier(len(calls))

    def run(call):
        try:
            barrier.wait(timeout=BARRIER_TIMEOUT)
            return call()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return list(pool.map(run, calls))


def outcome(response) -> tuple:
    data = response.data if isinstance(getattr(response, "data", None), dict) else {}
    return response.status_code, data.get("code")


class PostgresRaceTestCase(TransactionTestCase):
    """Request helpers of ``FormApiTestCase`` on a ``TransactionTestCase`` (threads must see committed rows)."""

    payload = FormApiTestCase.payload
    url = FormApiTestCase.url
    send_code = FormApiTestCase.send_code
    check_code = FormApiTestCase.check_code
    verified_answer = FormApiTestCase.verified_answer

    def setUp(self):
        if connection.vendor != "postgresql":
            raise unittest.SkipTest("Real concurrency needs PostgreSQL row locks; the CI unit job runs these.")
        super().setUp()
        cache.clear()
        self.storage = use_in_memory_storage(self)
        self.client = APIClient()

    def publish(self, items=None, *, settings=None, **fields):
        return make_published_form(items=items, settings=settings, **fields)

    def submit_call(self, form, version, answers, client, **kwargs):
        body = self.payload(version, answers, **kwargs)
        url = self.url(form, "responses/")
        return lambda: client.post(url, body, format="json")
