"""Reading what an admin action returned, the way the changelist view would treat it, and which rows it created.

Actions were written for a browser: most return nothing (stay on the changelist) or a redirect, some stream a file,
and some render an intermediate page (a form asking for more input, an "are you sure" step). The last kind cannot
be completed over MCP, so the call fails and its transaction rolls back whatever the action already did.

An action that creates rows (a copied campaign) tells the browser only in a message, so the call collects the rows
first saved while the action runs and returns their ids, for the models the generic tools can read.
"""

import threading
import uuid
from contextlib import contextmanager

from django.db.models.signals import post_save
from django.http import FileResponse, HttpResponseBase, StreamingHttpResponse

from apps.core.services.db_tools.safe_orm import record_repr

from ...core import ToolError
from ..bridge.exposure import is_exposed

FILE_NOTE = "The action produced a file download; files are not delivered over MCP. Download it in I2G Admin."
MAX_CREATED = 50


def interpret(response) -> str | None:
    """``None`` when the action finished, a note when it produced a file; ToolError for an intermediate page."""
    if response is None or not isinstance(response, HttpResponseBase):
        return None
    if 300 <= response.status_code < 400:
        return None
    if isinstance(response, FileResponse | StreamingHttpResponse) or "attachment" in response.get(
        "Content-Disposition", ""
    ):
        return FILE_NOTE
    raise ToolError("This action needs its own page in I2G Admin (it asks for more input); run it there.")


@contextmanager
def created_rows():
    """The rows first saved in this thread while the block runs (``bulk_create`` sends no signal, so not those)."""
    rows, thread = [], threading.get_ident()

    def collect(sender, instance, created, raw=False, **kwargs):
        if created and not raw and threading.get_ident() == thread:
            rows.append(instance)

    uid = f"mcp-action-created-{uuid.uuid4()}"
    post_save.connect(collect, weak=False, dispatch_uid=uid)
    try:
        yield rows
    finally:
        post_save.disconnect(dispatch_uid=uid)


def created_summary(model, rows) -> tuple[list[dict], int]:
    """``({model, pk}`` per new row of a model the generic tools read, at most ``MAX_CREATED``; total)``. Rows of the
    action's own model also carry their text (a copy's name); other rows' text can hold addresses, so it stays out."""
    readable = [row for row in rows if is_exposed(type(row))]
    created = []
    for row in readable[:MAX_CREATED]:
        entry = {"model": row._meta.label, "pk": str(row.pk)}
        if type(row) is model:
            entry["repr"] = record_repr(row)
        created.append(entry)
    return created, len(readable)
