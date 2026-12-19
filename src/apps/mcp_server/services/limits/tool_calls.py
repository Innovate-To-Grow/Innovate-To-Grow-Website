"""Per-connection limits on tool calls: one bucket for reads, one for writes (``view-mcp-read`` /
``view-mcp-write`` in Site Settings → Request Limits). One POST to /mcp can carry any tool, so the route scope cannot
tell them apart; the runner asks here before each call. Counters fail open and, with no shared cache (production has
no Redis), each process allows its share of the limit, as the per-view DRF throttles do.
"""

import math

from django.conf import settings

from apps.core.services.request_limits.enforcement.limiter import live_processes
from apps.core.services.request_limits.runtime import context, store
from apps.core.services.request_limits.view_limits import view_rate

READ_SCOPE = "view-mcp-read"
WRITE_SCOPE = "view-mcp-write"


def tool_call_retry_after(connection, access: str) -> int | None:
    """Seconds to wait when ``connection`` has used up its calls of this kind, else None (the call is counted)."""
    scope = READ_SCOPE if access == "read" else WRITE_SCOPE
    rate = view_rate(scope)
    if rate is None:
        return None
    now = context.clock()
    allowed = rate.requests
    if settings.REQUEST_RATE_LIMITS_ENABLED and store.mode() != store.SHARED:
        allowed = max(1, math.ceil(rate.requests / live_processes(now)))
    if store.hit(f"{scope}|c:{connection.pk}", rate.period, now) > allowed:
        return store.window_reset(rate.period, now)
    return None
