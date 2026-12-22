"""The MCP tool-call limits, counted from the call log (``McpCallLog``) in the database: every call writes its row before
it runs, so the counts are exact across processes and tasks, with no shared cache (production has no Redis). Windows
slide: a limit holds over any ``period`` seconds, and a refusal names the seconds until the oldest counted call leaves.
The rates are the per-view limits in Site Settings → Request Limits:

- ``view-mcp-read`` / ``view-mcp-write``: read, and write or destructive, tool calls per connection. One POST to /mcp
  can carry any tool, so the route scope cannot tell them apart; the runner asks here before each call. A call refused
  for its rate is not counted, so waiting the seconds a refusal names is always enough.
- ``view-mcp-rows``: records the read tools may hand one Admin per hour, over all of the Admin's connections, so no
  grant (nor a second one) can page the member directory or every registration out to an AI vendor; bulk exports
  belong in I2G Admin's own export. Each successful read stores its records on its row (``rows_read``). Once the budget
  is spent, a read that returns records is refused, except a read of one record (``Tool.single_record``), so a task
  can finish; the read that crosses the budget still returns (at most one page over).
"""

import math
from datetime import timedelta

from django.db.models import Sum
from django.utils import timezone

from apps.core.services.request_limits.view_limits import view_rate
from apps.mcp_server.models import McpCallLog

READ_SCOPE = "view-mcp-read"
WRITE_SCOPE = "view-mcp-write"
ROWS_SCOPE = "view-mcp-rows"
_READ = "read"


def _seconds_until(moment, now) -> int:
    return max(1, math.ceil((moment - now).total_seconds()))


def _counted_calls(connection, access: str, since):
    kinds = [_READ] if access == _READ else ["write", "full"]
    calls = McpCallLog.objects.filter(connection=connection, created_at__gt=since, access__in=kinds)
    return calls.exclude(status=McpCallLog.Status.RATE_LIMITED)


def tool_call_retry_after(connection, access: str, *, now=None) -> int | None:
    """Seconds to wait when ``connection`` made more calls of this kind than its rate allows in the window, the call
    being checked included (its row exists already), else None."""
    rate = view_rate(READ_SCOPE if access == _READ else WRITE_SCOPE)
    if rate is None:
        return None
    now = now or timezone.now()
    period = timedelta(seconds=rate.period)
    calls = _counted_calls(connection, access, now - period)
    over = calls.count() - rate.requests
    if over <= 0:
        return None
    # This call is refused and stops counting: the next one fits once the ``over`` oldest calls left the window.
    oldest = calls.order_by("created_at").values_list("created_at", flat=True)[over - 1]
    return _seconds_until(oldest + period, now)


def read_rows_retry_after(owner_id, *, now=None) -> int | None:
    """Seconds until the Admin ``owner_id`` may read records again when their connections read the whole budget in the
    window, else None."""
    rate = view_rate(ROWS_SCOPE)
    if rate is None:
        return None
    now = now or timezone.now()
    period = timedelta(seconds=rate.period)
    reads = McpCallLog.objects.filter(actor_id=owner_id, created_at__gt=now - period, rows_read__gt=0)
    used = reads.aggregate(total=Sum("rows_read"))["total"] or 0
    if used < rate.requests:
        return None
    # Free again once enough of the oldest reads left the window to bring the total under the budget.
    for created_at, rows in reads.order_by("created_at").values_list("created_at", "rows_read").iterator():
        used -= rows
        if used < rate.requests:
            return _seconds_until(created_at + period, now)
    # A budget of 0 (only a row edited outside its form holds one) never frees up: wait a whole window each time.
    return rate.period
