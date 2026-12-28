"""What a running tool knows: who it acts as, through which connection, and where it records what it changed."""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from django.db import transaction

from apps.mcp_server.models import McpCallLog, McpChange

from ...audit.policies import WITHHELD_NOTE, rollback_notes
from ...audit.revisions import review_rows
from ...audit.snapshots import lost_on_rollback, serialize_rows, withheld
from .base import FULL, WRITE, ApprovalRequired, ToolError

logger = logging.getLogger(__name__)


@dataclass
class PendingChange:
    operation: str
    model_label: str
    object_pk: str
    object_repr: str
    before: list
    # What the snapshot leaves out (``snapshots.withheld``): compared after the write, never stored.
    withheld: dict = field(default_factory=dict, repr=False)


@dataclass
class ToolContext:
    """``user`` is the connection's owner (an active Admin, re-checked on every request); ``request`` is the real
    HTTP request to ``/mcp`` (its IP and host); ``call`` is this call's audit row. ``approved`` is set when an Admin
    approved exactly this call in I2G Admin (``core.approvals``); ``rows_read`` counts the records a read returned."""

    connection: Any
    user: Any
    request: Any
    call: McpCallLog
    side_effects: list[str] = field(default_factory=list)
    partial: bool = False
    approved: bool = False
    checking_download: bool = False
    rows_read: int = 0
    revision: str = ""
    approved_revision: str = ""
    approval_id: object = None
    approved_preview: dict = field(default_factory=dict, repr=False)
    # Extra display data for the signed-in reviewer. Excluded from MCP responses and call summaries.
    admin_review: dict = field(default_factory=dict, repr=False)
    _changes: int = 0
    _after_failure: list[Callable[[], None]] = field(default_factory=list)

    def claim(self, approval):
        from .approvals import claim

        claim(approval, self.call)
        self.approved = True
        self.approval_id = approval.pk
        self.approved_preview = approval.preview
        self.approved_revision = approval.preview.get("review_revision", "")

    def bind_state(self, state) -> None:
        """Tie approval to the reviewed state, without storing raw values in the preview."""
        from django.utils.crypto import salted_hmac

        from .approvals import arguments_hash

        self.revision = salted_hmac(
            "mcp.admin.state", f"{self.connection.pk}:{self.revision}:{arguments_hash(state)}", algorithm="sha256"
        ).hexdigest()
        if self.approved and self.call.tool != "execute_admin_operation":
            self.verify_review()

    def verify_review(self):
        """Release a stale decision after rollback so an identical request can get a fresh review immediately."""
        if self.approved_revision != self.revision:
            from .approvals import lapse

            self.after_failure(lambda: lapse(self.approval_id))
            raise ToolError("The reviewed data changed. Request a fresh preview and approval in I2G Admin.")

    def bind_rows(self, rows, **extra) -> None:
        self.bind_state({"rows": review_rows(rows, lock=self.approved or self.checking_download), **extra})

    @property
    def client_ip(self) -> str | None:
        return getattr(self.call, "request_ip", None)

    def require_approval(self, reasons, preview, *, guidance: str = "", access=FULL) -> None:
        """Stop a destructive write here, before it changes anything, unless an Admin approved exactly this call:
        the runner turns it into an approval request (and refuses it below full access, adding ``guidance``: what
        the AI can do at that level instead)."""
        if (
            reasons
            and self.approved
            and (not self.connection.allows(access) or access == FULL and self.approved_preview.get("ordinary_save"))
        ):
            from .approvals import lapse

            self.after_failure(lambda: lapse(self.approval_id))
            raise ToolError("The required access changed. Request a fresh preview in I2G Admin.")
        if reasons and not self.approved:
            if access == WRITE:
                preview = {**preview, "ordinary_save": True}
            raise ApprovalRequired(reasons, preview, guidance, access=access)

    def count_rows(self, rows: int) -> None:
        """Count records a read tool returns against the Admin's hourly budget (``view-mcp-rows``)."""
        self.rows_read += max(0, int(rows))

    def begin_change(self, operation: str, model_label: str, rows, *, object_pk="", object_repr="") -> PendingChange:
        """Snapshot ``rows`` (model instances: the object and what changes with it) before a write. A write the
        rollback cannot fully undo (``policies.rollback_notes``) makes the call partial, with the reason noted."""
        before = serialize_rows(rows)
        for note in rollback_notes(rows):
            self._partial_because(note)
        repr_ = str(object_repr or "")[:300]
        return PendingChange(operation, model_label, str(object_pk or ""), repr_, before, withheld(rows))

    def finish_change(self, pending: PendingChange, rows, *, object_pk=None, object_repr=None) -> McpChange:
        """Snapshot ``rows`` after the write and store the change (inside the call's transaction). A write that
        changed what snapshots leave out (``snapshots.lost_on_rollback``) makes the call partial, with what it was."""
        after = serialize_rows(rows)  # first: a snapshot too large to keep stores no change
        self._changes += 1
        lost = lost_on_rollback(pending.withheld, withheld(rows))
        if lost:
            self._partial_because(WITHHELD_NOTE.format(items="; ".join(lost)))
        return McpChange.objects.create(
            call=self.call,
            operation=pending.operation,
            model_label=pending.model_label,
            object_pk=str(object_pk if object_pk is not None else pending.object_pk)[:255],
            object_repr=str(object_repr if object_repr is not None else pending.object_repr)[:300],
            before=pending.before,
            after=after,
        )

    def _partial_because(self, note: str) -> None:
        self.mark_partial()
        if note not in self.side_effects:
            self.note_side_effect(note)

    def note_side_effect(self, text: str) -> None:
        """Record an effect outside the database (an email sent, a Sheet written): the call cannot be fully undone."""
        self.side_effects.append(text)

    def mark_partial(self) -> None:
        """A rollback of this call restores the recorded rows only (an admin action may have done more)."""
        self.partial = True

    def after_failure(self, hook: Callable[[], None]) -> None:
        """Run ``hook`` if the call fails, after its transaction rolled back: a sync's failure log, written inside
        the call's transaction, would otherwise be rolled back with everything else."""
        self._after_failure.append(hook)

    def run_after_failure(self) -> None:
        for hook in self._after_failure:
            try:
                with transaction.atomic():
                    hook()
            except Exception:  # noqa: BLE001 - a failure log that cannot be written must not hide the call's error.
                logger.exception("An MCP after-failure hook failed")

    @property
    def changed(self) -> bool:
        return self._changes > 0
