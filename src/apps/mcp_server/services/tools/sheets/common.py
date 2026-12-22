"""What the Google Sheet sync tools share: argument checks, admin permission checks, the revision a write must bring
back, and error text that is safe to return (no addresses, links or sheet ids)."""

import hashlib
import json
import re
from uuid import UUID

from django.core.cache import cache
from django.utils.crypto import constant_time_compare, salted_hmac

from ..core import ToolError
from ..core.admin_request import build_admin_request, model_admin_for, require_permission

IDENTIFIER = {"type": "string", "format": "uuid"}
REVISION = {
    "type": "string",
    "description": "The revision from the latest preview or status result, copied as is. The server refuses the "
    "call when the sheet or the records it changes moved on since.",
}
NO_INPUTS = {"properties": {}}

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
_URL_RE = re.compile(r"https?://\S+")
_ID_RE = re.compile(r"\b[A-Za-z0-9_-]{20,}\b")
# Phone numbers and other long digit runs (account or project numbers), with the usual separators inside.
_DIGITS_RE = re.compile(r"\+?\d[\d\s().-]{5,}\d")
_SPACE_RE = re.compile(r"\s+")


def inputs(**fields) -> dict:
    return {"properties": fields, "required": list(fields)}


def check_fields(arguments: dict, fields) -> None:
    if set(arguments) != set(fields):
        expected = ", ".join(sorted(fields)) or "no arguments"
        raise ToolError(f"Use exactly the fields of the tool schema ({expected}).")


def check_optional(arguments: dict, fields) -> None:
    """No arguments but ``fields``, each of them optional."""
    unknown = sorted(set(arguments) - set(fields))
    if unknown:
        allowed = ", ".join(sorted(fields))
        raise ToolError(f"Unknown argument(s): {', '.join(unknown)}. The tool takes only {allowed}, each optional.")


def uuid_arg(arguments: dict, key: str) -> UUID:
    try:
        return UUID(str(arguments[key]))
    except (KeyError, ValueError) as exc:
        raise ToolError(f"Supply a valid {key} UUID.") from exc


def require_admin(ctx, model, permission: str, obj=None):
    """``(model_admin, request)`` once the owner may ``permission`` ``obj`` (or the model) in I2G Admin."""
    request = build_admin_request(ctx, method="GET" if permission == "view" else "POST")
    model_admin = model_admin_for(model)
    require_permission(model_admin, request, permission, obj)
    return model_admin, request


def digest(value) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def revision(ctx, scope: str, state) -> str:
    """A version of ``state`` bound to this connection: a revision from another grant, or from before the data
    changed, never matches. It is a keyed digest, so it reveals nothing of the rows it covers."""
    key = f"mcp.sheets.{scope}"
    return salted_hmac(key, f"{ctx.connection.pk}:{digest(state)}", algorithm="sha256").hexdigest()


def check_revision(supplied, current: str, preview_tool: str) -> None:
    if not isinstance(supplied, str) or not constant_time_compare(supplied, current):
        raise ToolError(
            f"Nothing was changed: the sheet or the records it updates changed since {preview_tool} ran (or the "
            f"revision is not one it gave). Run {preview_tool} again and show the user the new preview."
        )


def rows_state(*querysets) -> list:
    """A digest of every row a sync would overwrite, all stored values included: ``updated_at`` alone would miss a
    queryset ``update()``, which does not touch it."""
    state = []
    for queryset in querysets:
        model = queryset.model
        columns = [field.attname for field in model._meta.concrete_fields]
        rows = queryset.order_by("pk").values_list(*columns)
        state.append((model._meta.label_lower, digest([list(row) for row in rows])))
    return state


# A read-only preview reuses a sheet read this recent: previews are open to read grants, and every read spends the
# shared service account's Google quota. The approval preview and the sync itself always read the sheet afresh.
PREVIEW_READ_SECONDS = 20


def recent_read(source: list, fetch):
    """``fetch()``, or its result from the last PREVIEW_READ_SECONDS for the same ``source`` (config and sheet)."""
    key = "mcp-sheets-read:" + digest(source)
    records = cache.get(key)
    if records is None:
        records = fetch()
        cache.set(key, records, PREVIEW_READ_SECONDS)
    return records


def public_error(text: str, limit: int = 240) -> str:
    """An error message with email addresses, links, id-like strings (sheet ids, keys) and phone or other long
    numbers masked."""
    text = _URL_RE.sub("[link]", str(text or ""))
    text = _EMAIL_RE.sub("[address]", text)
    text = _ID_RE.sub("[id]", text)
    text = _DIGITS_RE.sub(lambda match: "[number]" if sum(c.isdigit() for c in match[0]) >= 7 else match[0], text)
    text = _SPACE_RE.sub(" ", text).strip()
    return text[:limit] + ("…" if len(text) > limit else "")


def sheet_hint(sheet_id: str) -> str:
    """Enough of a sheet id to tell two sheets apart, never the whole id."""
    return f"…{sheet_id[-4:]}" if sheet_id else ""
