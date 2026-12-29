"""Undo one MCP call: put every row it changed back the way it was, as the Admin who asks for it.

Rollback reads the call's ``McpChange`` snapshots, newest first. Unless forced, it first looks for later edits to
those rows (``conflicts``) and changes nothing when it finds any. Then, in one transaction, it deletes the rows the
call created (children first) and saves every ``before`` record back (parents first, many-to-many included: from the
row's own list on an update, from the snapshotted link rows on a delete, never both); see ``restorer``. Rows the call
snapshotted but left as they were are neither checked nor written: a later edit to them stays. A redirect the call
created is switched off instead of deleted (redirects cannot be deleted). Rows the audit trail never restores
(credentials, MCP-only data, rows only their own admin pages change) are refused, and a restored row that points at a
row gone since the call stops the rollback. The security fields (``policies.security_fields``) are never written,
forced or not: an existing row keeps its own, a recreated row gets them closed. Each row it touches needs the same
I2G Admin permission a person would need to make that edit by hand, and each leaves a history line ("Rolled back MCP
call …"), so a rollback is audited like any other admin edit.
"""

from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import IntegrityError, OperationalError, connection, transaction
from django.utils import timezone

from apps.cms.models import CMSBlock, CMSPage, RouteRedirect
from apps.cms.services.pages.blocks.references import lock_block_pages
from apps.cms.services.routing.route_write_locks import lock_page_routes
from apps.core.utils.access import user_is_admin
from apps.mcp_server.models import McpCallLog

from .conflicts import RollbackError, find_conflicts
from .policies import run_after_rollback
from .restorer import Restorer

__all__ = ["RollbackError", "open_changes", "rollback_call"]


def _refusal(call) -> str:
    if call.rolled_back_at is not None:
        return "This call was already rolled back."
    if call.status != McpCallLog.Status.SUCCESS:
        return "Only a call that succeeded changed anything to roll back."
    if call.reversibility == McpCallLog.Reversibility.NONE:
        return "This call changed nothing in the database."
    return "This call cannot be undone (its effects outside the database cannot be taken back)."


def _check_links(labels) -> None:
    """Foreign keys are checked at commit; check them now, so a restored row pointing at a row deleted since the call
    is refused like any other misfit instead of failing the commit."""
    tables = [apps.get_model(label)._meta.db_table for label in sorted(labels)]
    try:
        connection.check_constraints(table_names=tables)
    except IntegrityError as exc:
        raise RollbackError(f"A restored row points at a row deleted since the call: {exc}") from exc


def open_changes(call) -> list:
    return list(reversed(list(call.changes.filter(rolled_back_at__isnull=True).order_by("created_at"))))


def _lock_removed_routes(page_ids, redirect_ids):
    routes = set(CMSPage.objects.filter(pk__in=page_ids).values_list("route", flat=True))
    redirects = RouteRedirect.objects.filter(pk__in=redirect_ids).values_list("source_path", "destination_path")
    destinations = set()
    for source, destination in redirects:
        routes.update((source, destination))
        destinations.add(destination)
    try:
        locked = lock_page_routes(routes) if routes else ()
    except ValidationError as exc:
        raise RollbackError(" ".join(exc.messages)) from exc
    return locked, CMSPage.objects.filter(route__in=destinations).values_list("pk", flat=True)


def _cms_rollback_scope(changes):
    """The historical page/block IDs and the rows rollback removes through their model methods."""
    page_ids, block_ids, removing_pages, redirects = set(), set(), set(), set()
    for change in changes:
        before = {(record["model"], str(record["pk"])) for record in change.before}
        for record in change.after:
            if (record["model"], str(record["pk"])) not in before:
                if record["model"] == "cms.cmspage":
                    removing_pages.add(str(record["pk"]))
                elif record["model"] == "cms.routeredirect":
                    redirects.add(record["pk"])
        if change.model_label.lower() == "cms.cmspage" and change.object_pk:
            page_ids.add(str(change.object_pk))
        for record in [*change.before, *change.after]:
            if record["model"] == "cms.cmspage":
                page_ids.add(str(record["pk"]))
            elif record["model"] == "cms.cmsblock":
                block_ids.add(record["pk"])
                if page_id := record.get("fields", {}).get("page"):
                    page_ids.add(str(page_id))
    return page_ids, block_ids, removing_pages, redirects


def _lock_cms_rows(changes) -> None:
    """Hold every affected page before its blocks, including rows removed or moved by forced rollback."""
    page_ids, block_ids, removing_pages, redirects = _cms_rollback_scope(changes)
    page_ids.update(str(pk) for pk in CMSBlock.objects.filter(pk__in=block_ids).values_list("page_id", flat=True))
    # Page deletion and redirect deactivation use model methods taking route locks first.
    # Ordinary block edits and raw restores never need those advisory locks.
    routes, destinations = _lock_removed_routes(removing_pages, redirects)
    page_ids.update(destinations)
    try:
        pages = lock_block_pages(page_ids, nowait=bool(routes))
    except OperationalError as exc:
        if getattr(exc.__cause__, "pgcode", None) == "55P03":
            raise RollbackError("A CMS page is being edited. Reload the call and try again.") from exc
        raise
    if CMSPage.objects.filter(pk__in=removing_pages).exclude(route__in=routes).exists():
        raise RollbackError("A page moved while preparing rollback. Reload the call and try again.")
    current = RouteRedirect.objects.select_for_update().filter(pk__in=redirects)
    if any(
        source not in routes or dest not in routes
        for source, dest in current.values_list("source_path", "destination_path")
    ):
        raise RollbackError("A redirect moved while preparing rollback. Reload the call and try again.")
    list(CMSBlock.objects.select_for_update().filter(pk__in=block_ids, page_id__in=pages).order_by("pk"))
    if CMSBlock.objects.filter(pk__in=block_ids).exclude(page_id__in=pages).exists():
        raise RollbackError("A block moved while preparing rollback. Reload the call and try again.")


def rollback_call(call, *, actor, force: bool = False, validate=None) -> dict:
    """Roll back ``call`` as ``actor``.

    Returns ``{"restored": [...], "conflicts": [...], "rolled_back": bool}``: ``restored`` lists only the rows it
    wrote. With conflicts and no ``force`` nothing changes and ``rolled_back`` is False. Raises ``RollbackError`` when
    the call cannot or may not be rolled back; nothing is changed then either.
    """
    if not user_is_admin(actor):
        raise RollbackError("Only an Admin can roll back an MCP call.")
    with transaction.atomic():
        locked = McpCallLog.objects.select_for_update().get(pk=call.pk)
        if not locked.can_roll_back:
            raise RollbackError(_refusal(locked))
        changes = open_changes(locked)
        _lock_cms_rows(changes)
        if validate is not None:
            validate(changes)
        conflicts = find_conflicts(changes)
        if conflicts and not force:
            return {"restored": [], "conflicts": conflicts, "rolled_back": False}
        restorer = Restorer(locked, actor)
        for change in changes:
            restorer.apply(change)
        _check_links(restorer.touched)
        run_after_rollback(restorer.touched)
        now = timezone.now()
        locked.changes.filter(pk__in=[change.pk for change in changes]).update(rolled_back_at=now)
        McpCallLog.objects.filter(pk=locked.pk).update(rolled_back_at=now, rolled_back_by=actor, updated_at=now)
    call.rolled_back_at, call.rolled_back_by = now, actor
    return {"restored": restorer.restored, "conflicts": conflicts, "rolled_back": True}


def roll_back_batch(calls, *, actor):
    """Undo the selected calls in order, recording the rows skipped without forcing any rollback."""
    done, skipped = 0, []
    for call in calls:
        try:
            result = rollback_call(call, actor=actor)
        except RollbackError as exc:
            skipped.append(f"{call.tool} at {call.created_at:%Y-%m-%d %H:%M}: {exc}")
            continue
        if result["rolled_back"]:
            done += 1
        else:
            skipped.append(f"{call.tool} at {call.created_at:%Y-%m-%d %H:%M}: later changes conflict")
    return done, skipped
