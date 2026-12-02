"""The finer, per-view limits (``config/settings/base/integrations/request_limits/defaults/view_scopes.py``), read live.

Each per-view limit is a request-limit scope with a ``parent`` route scope. ``view_rate(scope)`` is its rate now:

- request limiter on: the scope's policy row as this process sees it (``runtime.registry``: re-read every
  ``controller.state_refresh_seconds``, at once after a save in this process), so an admin edit applies without a
  restart. Smart limit on (the default) takes priority over the manual limit: the seed × the parent's Smart factor,
  clamped to the scope's floor, and never tightened for a P0 or fixed scope; Smart off: the manual limit (capped by
  the per-caller ceiling); disabled: no limit;
- request limiter off (``REQUEST_RATE_LIMITS_ENABLED`` false, as in the test settings): the seed from
  ``REQUEST_RATE_LIMITS``, without reading the database: the behaviour before this feature.

The views keep their own keys, caches and windows (DRF's sliding history); the limits are not divided by the live
process count. ``PolicyRateThrottle`` / ``MemberRateThrottle`` are the DRF bases; ``failure_lockout`` and
``record_failure`` count failures (a shared password) in the request-limit counter store (with per-process counters,
each process allows its share of the live processes, like the route limits).
"""

import math
from dataclasses import dataclass, replace

from django.conf import settings
from rest_framework.throttling import SimpleRateThrottle

from ..enforcement.limiter import live_processes
from ..rules.limits import effective_limits
from ..runtime import context, registry, store
from ..runtime.context import section


@dataclass(frozen=True)
class ViewRate:
    requests: int
    period: int


def _seed(spec) -> ViewRate | None:
    return ViewRate(spec["requests"], spec["period_seconds"]) if spec["enabled"] else None


def view_rate(scope: str) -> ViewRate | None:
    """The per-view limit ``scope``'s rate now, or None when it does not limit."""
    spec = section("scopes")[scope]
    if not settings.REQUEST_RATE_LIMITS_ENABLED:
        return _seed(spec)
    configs = registry.configs(context.clock())
    config = configs.get(scope)
    if config is None:
        return _seed(spec)
    if not config.enabled:
        return None
    parent = configs.get(spec["parent"])
    factor = parent.factor if parent is not None and parent.smart else 1.0
    limits = effective_limits(replace(config, factor=factor))
    return ViewRate(limits.per_identity, limits.period)


class PolicyRateThrottle(SimpleRateThrottle):
    """A DRF throttle whose rate is the per-view limit ``policy_scope``, read on every request (DRF builds a new
    throttle per request). ``scope`` stays the cache-key prefix, so the keys are what they always were."""

    policy_scope = ""

    def get_rate(self):
        return view_rate(self.policy_scope)

    def parse_rate(self, rate):
        if rate is None:
            return None, None
        return rate.requests, rate.period


class MemberRateThrottle(PolicyRateThrottle):
    """Per signed-in member (the key DRF's ``UserRateThrottle`` uses for one). An anonymous request is not limited
    here, never keyed on the client IP: these throttles sit on views that require a member, and sign-in and code
    flows must not share a campus-wide bucket."""

    def get_cache_key(self, request, view):
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return None
        return self.cache_format % {"scope": self.scope, "ident": user.pk}


def _window(scope: str, bucket: str, now: float):
    rate = view_rate(scope)
    if rate is None:
        return None, None
    return rate, store.window_key(f"fail|{scope}|{bucket}", rate.period, now)


def _allowed(rate, now: float) -> int:
    if not settings.REQUEST_RATE_LIMITS_ENABLED:
        return rate.requests
    # Per-process counters (no shared store): each process allows its share, so the site-wide total holds.
    return max(1, math.ceil(rate.requests / live_processes(now)))


def failure_lockout(scope: str, bucket: str = "*") -> int | None:
    """Seconds until ``bucket`` may try again when it has used up the per-view limit ``scope``'s failures in the
    current window (fixed windows in the counter store), else None."""
    now = context.clock()
    rate, name = _window(scope, bucket, now)
    if rate is None:
        return None
    failures = store.get(name)
    if isinstance(failures, int) and failures >= _allowed(rate, now):
        return store.window_reset(rate.period, now)
    return None


@dataclass
class Attempt:
    """One attempt at a check limited by its failures, counted before the check runs (``reserve_attempt``)."""

    counter: str | None = None
    # Seconds until the bucket may try again when this attempt is over the limit (it must then be refused), else None.
    retry_after: int | None = None

    def succeeded(self) -> None:
        """A successful attempt is no failure: give its count back."""
        if self.counter is not None and self.retry_after is None:
            store.unhit(self.counter)
            self.counter = None


def reserve_attempt(scope: str, bucket: str = "*") -> Attempt:
    """Count one attempt of ``bucket`` against the per-view limit ``scope``'s failures before it is checked.

    The count is one atomic increment, so concurrent attempts cannot all pass a limit read before any of them was
    counted (a slow check, such as a password hash, would otherwise let a burst through at once). Call
    ``Attempt.succeeded`` when the check passes; a failed one stays counted.
    """
    now = context.clock()
    rate, name = _window(scope, bucket, now)
    if rate is None:
        return Attempt()
    attempt = Attempt(counter=name)
    if store.hit(f"fail|{scope}|{bucket}", rate.period, now) > _allowed(rate, now):
        attempt.retry_after = store.window_reset(rate.period, now)
    return attempt


def record_failure(scope: str, bucket: str = "*") -> None:
    """Count one failure of ``bucket`` against the per-view limit ``scope``."""
    now = context.clock()
    rate, _name = _window(scope, bucket, now)
    if rate is not None:
        store.hit(f"fail|{scope}|{bucket}", rate.period, now)
