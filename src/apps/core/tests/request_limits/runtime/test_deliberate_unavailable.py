"""A 503 the app answers on purpose never makes Smart limit shed other scopes.

The SES webhook answers 503 to everyone while no topic is configured, and a sign-in code the delivery rate holds back
is answered 503 with Retry-After. Both were counted as server errors, so an anonymous caller sending about 20 of them
per window made every process assess overload and cut P3, then P2, then P1 site-wide although the servers were idle.
Only other 5xx (an unhandled exception, a failing upstream) say the site is failing.
"""

from django.core.cache import cache
from django.http import JsonResponse
from django.test import TestCase, override_settings
from django.urls import path
from django.views.decorators.csrf import csrf_exempt
from rest_framework.test import APIClient

from apps.core.models import RequestRateLimitState
from apps.core.services.request_limits.runtime import signals, smart

from ..helpers import START, isolate, limiter_on

CALLER, VISITOR = "203.0.113.66", "198.51.100.10"


def _view(scope, status):
    @csrf_exempt
    def view(request):
        return JsonResponse({"detail": "answer"}, status=status)

    view.rate_limit_scope = scope
    return view


urlpatterns = [
    path("not-configured/", _view("t-p1", 503), name="not-configured"),
    path("crash/", _view("t-p1", 500), name="crash"),
    path("page/", _view("t-p2", 200), name="page"),
]


@override_settings(ROOT_URLCONF=__name__)
@limiter_on()
class DeliberateUnavailableTests(TestCase):
    def setUp(self):
        cache.clear()
        self.clock = isolate(self)
        self.client = APIClient()

    def windows(self, path, count=3):
        """``count`` signal windows of 20 answers from ``path`` and a few page views; then the last one is assessed."""
        for _ in range(count):
            for _ in range(20):
                self.client.post(path, REMOTE_ADDR=CALLER)
            for _ in range(5):
                self.assertEqual(self.client.get("/page/", REMOTE_ADDR=VISITOR).status_code, 200)
            self.clock.advance(16)
        self.client.get("/page/", REMOTE_ADDR=VISITOR)  # the first request after a window assesses it

    def factors(self):
        return dict(RequestRateLimitState.objects.filter(scope__startswith="t-").values_list("scope", "factor"))

    def test_deliberate_503s_never_shed_other_scopes(self):
        self.windows("/not-configured/")

        self.assertNotEqual(smart.LAST.get("pressure"), "overload")
        self.assertEqual({factor for factor in self.factors().values() if factor != 1.0}, set())

    def test_unexpected_server_errors_still_shed(self):
        self.windows("/crash/")

        self.assertEqual(smart.LAST.get("pressure"), "overload")
        self.assertLess(self.factors()["t-p2"], 1.0)

    def test_every_other_5xx_still_counts_as_a_server_error(self):
        for status in (500, 502, 503, 504):
            signals.record("t-p1", status, 1.0, START)

        self.assertEqual((signals.WINDOW.scopes["t-p1"].requests, signals.WINDOW.scopes["t-p1"].errors), (4, 3))
