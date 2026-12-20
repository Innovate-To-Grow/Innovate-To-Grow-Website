"""Per-connection limits on tool calls: one bucket for reads, one for writes (``view-mcp-read`` /
``view-mcp-write`` in Site Settings → Request Limits). One POST to /mcp can carry any tool, so the route scope cannot
tell them apart; the runner asks here before each call. Counters fail open and, with no shared cache (production has
no Redis), each process allows its share of the limit, as the per-view DRF throttles do.

``view-mcp-rows`` caps how many records the read tools may hand one connection per hour, so a grant cannot page the
member directory or every registration out to an AI vendor (bulk exports belong in I2G Admin's own export). A read
that returns records is refused once the hour's budget is spent; the read that crosses it still returns (at most one
page over).
"""

import math

from django.conf import settings

from apps.core.services.request_limits.enforcement.limiter import live_processes
from apps.core.services.request_limits.runtime import context, store
from apps.core.services.request_limits.view_limits import view_rate

READ_SCOPE = "view-mcp-read"
WRITE_SCOPE = "view-mcp-write"
ROWS_SCOPE = "view-mcp-rows"


def _allowed(rate, now) -> int:
    if settings.REQUEST_RATE_LIMITS_ENABLED and store.mode() != store.SHARED:
        return max(1, math.ceil(rate.requests / live_processes(now)))
    return rate.requests


def tool_call_retry_after(connection, access: str) -> int | None:
    """Seconds to wait when ``connection`` has used up its calls of this kind, else None (the call is counted)."""
    scope = READ_SCOPE if access == "read" else WRITE_SCOPE
    rate = view_rate(scope)
    if rate is None:
        return None
    now = context.clock()
    if store.hit(f"{scope}|c:{connection.pk}", rate.period, now) > _allowed(rate, now):
        return store.window_reset(rate.period, now)
    return None


def _rows_bucket(connection) -> str:
    return f"{ROWS_SCOPE}|c:{connection.pk}"


def read_rows_retry_after(connection) -> int | None:
    """Seconds to wait when ``connection`` already read its share of records this window, else None (nothing is
    counted here: ``count_read_rows`` adds what the read returned)."""
    rate = view_rate(ROWS_SCOPE)
    if rate is None:
        return None
    now = context.clock()
    used = store.get(store.window_key(_rows_bucket(connection), rate.period, now))
    if int(used or 0) >= _allowed(rate, now):
        return store.window_reset(rate.period, now)
    return None


def count_read_rows(connection, rows: int) -> None:
    """Add the records a read returned to the connection's budget."""
    rate = view_rate(ROWS_SCOPE)
    if rate is None or rows <= 0:
        return
    store.hit(_rows_bucket(connection), rate.period, context.clock(), amount=rows)
