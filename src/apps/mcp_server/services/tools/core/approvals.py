"""One signed-in decision per connection, tool and exact arguments. Named workflows require their owner."""

import hashlib
import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from apps.core.utils.access import user_is_admin
from apps.mcp_server.models import McpApproval, McpConnection
from apps.mcp_server.services.oauth.urls import issuer

from .base import PermissionDeniedError, ToolError
from .results import redact, to_json

APPROVAL_TTL = timedelta(minutes=10)
DECISION_URL = "admin:mcp_server_mcpapproval_decide"
Status = McpApproval.Status
NEXT_STEP = (
    "Nothing has changed. Show the user this preview and ask them to approve the request in I2G Admin at "
    "approval_url: only a signed-in Admin can approve it, you cannot. Once they have, call this tool again with exactly "
    "the same arguments within ten minutes. If they deny it, do not ask again."
)
DENIED = "An Admin denied this call in I2G Admin. Do not repeat it; ask the user what to do instead."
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
# Private note shown only on the decision page.
APPROVER_NOTE = "approver_note"
APPROVER_IS_ADMIN = Q(decided_by__is_active=True, decided_by__is_staff=True)


def arguments_hash(arguments: dict) -> str:
    canonical = json.dumps(arguments, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def approval_url(approval) -> str:
    return issuer() + reverse(DECISION_URL, args=[approval.pk])


def find(connection, tool_name: str, arguments: dict):
    """Prefer a live approval to the latest pending request or denial for this exact call."""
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
    if isinstance(preview, dict) and APPROVER_NOTE in preview:
        return {key: value for key, value in preview.items() if key != APPROVER_NOTE}
    return preview


def approver_note(preview) -> str:
    return str(preview.get(APPROVER_NOTE) or "") if isinstance(preview, dict) else ""


@transaction.atomic
def request(ctx, tool_name: str, arguments: dict, *, reasons, preview, existing=None) -> dict:
    """Persist the redacted request and return its browser review link."""
    # Serialize concurrent first calls. One human decision can authorize only one execution.
    McpConnection.objects.select_for_update().get(pk=ctx.connection.pk)
    existing = find(ctx.connection, tool_name, arguments) or existing
    if ctx.revision:
        preview = {**preview, "review_revision": ctx.revision}
    if existing is not None and existing.status == Status.APPROVED:
        raise ToolError("This request was already approved. Repeat the original call to execute it.")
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
            arguments=json.loads(to_json(redact(arguments))),
            arguments_hash=arguments_hash(arguments),
            preview=json.loads(to_json(preview)),
            expires_at=timezone.now() + APPROVAL_TTL,
            request_call=ctx.call,
        )
    step = NEXT_STEP
    if tool_name == "execute_admin_operation":
        step = (
            "The owner must use Apply in I2G Admin at approval_url. Do not repeat this call. "
            "Use preview_admin_operation with approval.status and approval_id to check the result."
            if approval.preview.get("finish_in_admin")
            else NEXT_STEP + " Only the connection owner can review a named workflow."
        )
    return {
        "status": "approval_required",
        "approval_id": str(approval.pk),
        "reason": approval.reason,
        "preview": for_client(approval.preview),
        "approval_url": approval_url(approval),
        "expires_in_seconds": max(0, int((approval.expires_at - timezone.now()).total_seconds())),
        "next_step": earlier + step,
    }


def _lock(approval):
    # Lock the base row before querying the joined approval and current grant.
    McpApproval.objects.select_for_update().filter(pk=approval.pk).values_list("pk", flat=True).first()


@transaction.atomic
def claim(approval, call) -> None:
    _lock(approval)
    now = timezone.now()
    usable = McpApproval.objects.filter(
        APPROVER_IS_ADMIN,
        pk=approval.pk,
        tool=getattr(call, "tool", None),
        arguments_hash=approval.arguments_hash,
        status=Status.APPROVED,
        expires_at__gt=now,
        connection_id=getattr(call, "connection_id", None),
        connection__owner_id=getattr(call, "actor_id", None),
        connection__revoked_at__isnull=True,
        connection__expires_at__gt=now,
        connection__owner__is_active=True,
        connection__owner__is_staff=True,
    )
    claimed = usable.update(status=Status.USED, used_at=now, execution_call=call, updated_at=now)
    if not claimed:
        raise ToolError(USED_UP)


def lapse(pk):
    McpApproval.objects.filter(pk=pk, status=Status.APPROVED).update(expires_at=timezone.now())


@transaction.atomic
def decide(approval, *, by, approve: bool) -> bool:
    _lock(approval)
    if (
        not user_is_admin(by)
        or not get_user_model()._default_manager.filter(pk=by.pk, is_staff=True, is_active=True).exists()
    ):
        return False
    now = timezone.now()
    open_request = McpApproval.objects.filter(
        pk=approval.pk,
        status=Status.PENDING,
        expires_at__gt=now,
        connection__revoked_at__isnull=True,
        connection__expires_at__gt=now,
    )
    open_request = open_request.filter(~Q(tool="execute_admin_operation") | Q(connection__owner=by))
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
