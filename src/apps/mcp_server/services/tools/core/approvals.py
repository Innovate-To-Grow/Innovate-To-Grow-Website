"""Out-of-band approval: a call that needs it asks, an Admin decides in I2G Admin, then the same call runs once.

Nothing in a tool result lets the client approve a call itself (there is no confirmation code to send back): the
result names the request's page in I2G Admin, which only a signed-in Admin can open. A call finds its approval by
connection, tool and the SHA-256 of its exact arguments, and the transaction that runs it claims the approval, so a
call that fails leaves it unused and two calls can never both use it. Each step lasts ``APPROVAL_TTL``: the request
until an Admin decides, an approval until the call runs, a denial for as long against the same call. A request nobody
decides in time, or an approval nobody uses in time, lapses and never runs anything (deny by default). An approval
also counts only while the Admin who gave it is still an active Admin (``owners.revocation`` ends it at once).
"""

import hashlib
import json
from datetime import timedelta

from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from apps.core.utils.access import user_is_admin
from apps.mcp_server.models import McpApproval
from apps.mcp_server.services.oauth.urls import issuer

from .base import PermissionDeniedError, ToolError
from .results import loggable_arguments, to_json

APPROVAL_TTL = timedelta(minutes=10)
DECISION_URL = "admin:mcp_server_mcpapproval_decide"
Status = McpApproval.Status
NEXT_STEP = (
    "Nothing has changed. Show the user this preview and ask them to approve the request in I2G Admin at "
    "approval_url: only a signed-in Admin can approve it, you cannot. Once they have, call this tool again with exactly "
    "the same arguments within ten minutes. If they deny it, do not ask again."
)
DENIED = "An Admin denied this call in I2G Admin. Do not repeat it; ask the user what to do instead."
# Appended to the description of every tool that always needs an approval.
TOOL_NOTE = (
    " Every call needs an Admin's approval in I2G Admin: the first call changes nothing and returns a preview and an "
    "approval_url; show the user the preview, and once an Admin approved it, call again with exactly the same "
    "arguments."
)
USED_UP = "That approval was just used or has lapsed. Call the tool again to request a new one."
LAPSED = (
    "An earlier approval of this exact call lapsed unused (approvals last 10 minutes), so this is a new request: ask "
    "the user to approve it again, then call again soon after. "
)
APPROVER_GONE = (
    "An earlier approval of this exact call no longer counts: the Admin who gave it is no longer an active Admin. "
    "This is a new request: ask the user to have an Admin approve it again. "
)
# A preview key only the Admin who decides sees (the decision page), never the AI client: what the AI is not told,
# such as that a member the call changes is an Admin.
APPROVER_NOTE = "approver_note"
APPROVER_IS_ADMIN = Q(decided_by__is_active=True, decided_by__is_staff=True)


def arguments_hash(arguments: dict) -> str:
    canonical = json.dumps(arguments, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def approval_url(approval) -> str:
    return issuer() + reverse(DECISION_URL, args=[approval.pk])


def find(connection, tool_name: str, arguments: dict):
    """The approval of exactly this call whose step is still running: an approved one first (while its Admin still
    is one), else the newest pending or denied one; None when there is none."""
    live = list(
        McpApproval.objects.filter(
            connection=connection,
            tool=tool_name,
            arguments_hash=arguments_hash(arguments),
            status__in=[Status.PENDING, Status.APPROVED, Status.DENIED],
            expires_at__gt=timezone.now(),
        )
        .filter(~Q(status=Status.APPROVED) | APPROVER_IS_ADMIN)
        .order_by("-created_at")[:10]
    )
    return next((approval for approval in live if approval.status == Status.APPROVED), live[0] if live else None)


def _earlier_approval(connection, tool_name: str, digest: str) -> str:
    """Why the latest approval of exactly this call, unused, no longer counts (it lapsed, or its Admin is no longer
    one), so a new request is not mistaken for a first one; "" when there is none."""
    earlier = (
        McpApproval.objects.filter(connection=connection, tool=tool_name, arguments_hash=digest, status=Status.APPROVED)
        .select_related("decided_by")
        .order_by("-decided_at")
        .first()
    )
    if earlier is None:
        return ""
    if not user_is_admin(earlier.decided_by):
        return APPROVER_GONE
    return LAPSED if earlier.expires_at <= timezone.now() else ""


def for_client(preview):
    """``preview`` as the AI client gets it: without the note only the approving Admin sees."""
    if isinstance(preview, dict) and APPROVER_NOTE in preview:
        return {key: value for key, value in preview.items() if key != APPROVER_NOTE}
    return preview


def approver_note(preview) -> str:
    """The note in ``preview`` that only the approving Admin sees; "" when there is none."""
    return str(preview.get(APPROVER_NOTE) or "") if isinstance(preview, dict) else ""


def request(ctx, tool_name: str, arguments: dict, *, reasons, preview, existing=None) -> dict:
    """The answer to a call that needs approval: its open request (stored now when there is none), never a code.
    ``PermissionDeniedError`` when an Admin denied the same call."""
    if existing is not None and existing.status == Status.DENIED:
        raise PermissionDeniedError(DENIED)
    approval = existing if existing is not None and existing.status == Status.PENDING else None
    earlier = ""
    if approval is None:
        earlier = _earlier_approval(ctx.connection, tool_name, arguments_hash(arguments))
        approval = McpApproval.objects.create(
            connection=ctx.connection,
            tool=tool_name,
            reason=" ".join(reasons)[:500],
            arguments=loggable_arguments(arguments),
            arguments_hash=arguments_hash(arguments),
            preview=json.loads(to_json(preview)),
            expires_at=timezone.now() + APPROVAL_TTL,
            request_call=ctx.call,
        )
    return {
        "status": "approval_required",
        "approval_id": str(approval.pk),
        "reason": approval.reason,
        "preview": for_client(approval.preview),
        "approval_url": approval_url(approval),
        "expires_in_seconds": max(0, int((approval.expires_at - timezone.now()).total_seconds())),
        "next_step": earlier + NEXT_STEP,
    }


def claim(approval, call) -> None:
    """Use ``approval`` for ``call``. Run inside the call's transaction, so a call that fails leaves it unused."""
    now = timezone.now()
    usable = McpApproval.objects.filter(APPROVER_IS_ADMIN, pk=approval.pk, status=Status.APPROVED, expires_at__gt=now)
    claimed = usable.update(status=Status.USED, used_at=now, execution_call=call, updated_at=now)
    if not claimed:
        raise ToolError(USED_UP)


def decide(approval, *, by, approve: bool) -> bool:
    """Record an Admin's decision on an open request whose connection is still live; False when it is too late.

    Either way the call's next step gets ``APPROVAL_TTL`` from now: approved, it must run by then; denied, the same
    call is refused until then."""
    now = timezone.now()
    open_request = McpApproval.objects.filter(
        pk=approval.pk,
        status=Status.PENDING,
        expires_at__gt=now,
        connection__revoked_at__isnull=True,
        connection__expires_at__gt=now,
    )
    decided = open_request.update(
        status=Status.APPROVED if approve else Status.DENIED,
        decided_by=by,
        decided_at=now,
        expires_at=now + APPROVAL_TTL,
        updated_at=now,
    )
    if decided:
        approval.refresh_from_db()
    return bool(decided)
