"""Rollback snapshots around a write: the record plus its inline children, before and after.

A write that touches more rows than a snapshot keeps still happens (the owner asked for it and the admin allowed
it) but is marked as not reversible, so the call log never promises a rollback it cannot do. Deletes are the
exception and refuse instead (see ``delete``): an unrecoverable delete is worse than asking for I2G Admin.
"""

from ....audit.snapshots import SnapshotTooLargeError, children_of, reload_rows
from ..related.formsets import inline_permissions

TOO_LARGE = "Too many related rows to snapshot; this change cannot be rolled back."


def inline_models(model_admin, request, obj=None) -> dict:
    """Include every editable dependency in the decision. Keep read-only log lists bounded."""
    return {
        inline.model: any(inline_permissions(inline, formset, request, obj).values())
        for formset, inline in model_admin.get_formsets_with_inlines(request, obj)
    }


def with_children(objs, child_models, *, reviewing=True) -> list:
    """``objs`` followed by the rows of ``child_models`` that point at each of them."""
    rows = list(objs)
    complete = {model for model, editable in child_models.items() if editable} if reviewing else ()
    for obj in objs:
        rows.extend(children_of(obj, child_models, complete=complete))
    return rows


def fresh_rows(objs, child_models) -> list:
    """What the write left: ``objs`` reloaded from the database, with their children."""
    return with_children(reload_rows(objs), child_models, reviewing=False)


def begin(ctx, operation: str, model, rows, *, object_pk="", object_repr=""):
    """``ctx.begin_change``, or ``None`` (and a recorded note) when the rows are too many to snapshot."""
    try:
        return ctx.begin_change(operation, model._meta.label, rows, object_pk=object_pk, object_repr=object_repr)
    except SnapshotTooLargeError:
        ctx.note_side_effect(TOO_LARGE)
        return None


def finish(ctx, pending, rows, **extra) -> None:
    if pending is None:
        return
    try:
        ctx.finish_change(pending, rows, **extra)
    except SnapshotTooLargeError:
        ctx.note_side_effect(TOO_LARGE)
