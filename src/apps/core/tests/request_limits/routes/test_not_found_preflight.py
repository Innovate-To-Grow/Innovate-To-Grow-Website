"""A CORS preflight to a missing path is never counted against the not-found fallback, while a plain request is."""

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.core.services.request_limits.runtime import signals

from ..helpers import TEST_SCOPES, isolate, limiter_on
from .test_middleware import scopes_with


@limiter_on()
class NotFoundPreflightTests(TestCase):
    def setUp(self):
        cache.clear()
        self.clock = isolate(self)
        self.client = APIClient()

    def test_preflights_to_missing_paths_are_not_limited_or_counted(self):
        with scopes_with(**{"not-found": {**TEST_SCOPES["t-p3"], "requests": 1, "global_cap": None}}):
            preflights = [
                self.client.options("/missing/", HTTP_ACCESS_CONTROL_REQUEST_METHOD="GET").status_code for _ in range(4)
            ]
            plain = [self.client.get("/missing/").status_code for _ in range(2)]

        self.assertNotIn(429, preflights)
        self.assertEqual(plain, [404, 429])
        self.assertEqual(signals.WINDOW.scopes["not-found"].limited, 1)
