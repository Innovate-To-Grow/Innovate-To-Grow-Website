"""D-17: one long string read in chunks, for a read the result cap (``core.results``) would cut: a record's field
(``get_record`` with ``field``) or a CMS block's data (``cms_get_page`` with ``block_id``).

A chunk holds at most 50,000 characters, and fewer when JSON escaping (quotes, backslashes, line breaks) would push
the result past the cap. ``next_offset`` is where the next chunk starts, null after the last one. A string field is
read as it is stored; any other value as its JSON text. A chunk counts as one record against the Admin's hourly read
budget, whatever its size.
"""

from ...core import ToolError
from ...core.admin_request import require_permission
from ...core.results import MAX_RESULT_CHARS, to_json
from ..bridge.lookup import load_object, open_admin, pk_arg
from ..bridge.serialize import record_data

CHUNK_CHARS = 50_000
# The escaped chunk and the result's other keys stay under the cap, so a chunk is never cut itself.
CHUNK_JSON_BUDGET = MAX_RESULT_CHARS - 2_000
OFFSET_PARAM = {
    "type": "integer",
    "minimum": 0,
    "description": "Where the chunk starts, in characters: 0 first, then the previous chunk's next_offset.",
}
_ESCAPED = {'"': 2, "\\": 2, "\n": 2, "\r": 2, "\t": 2, "\b": 2, "\f": 2}


def offset_arg(arguments: dict) -> int:
    value = arguments.get("offset", 0)
    if type(value) is not int or value < 0:
        raise ToolError("'offset' must be a whole number of characters, 0 or more (a chunk's next_offset).")
    return value


def as_text(value) -> tuple[str, str]:
    """``(text, format)``: a string as it is (``text``), any other value as its JSON text (``json``)."""
    return (value, "text") if isinstance(value, str) else (to_json(value), "json")


def chunk(text: str, offset: int) -> dict:
    if offset > len(text):
        raise ToolError(f"'offset' {offset} is past the end: the value has {len(text)} characters.")
    end = _chunk_end(text, offset)
    return {
        "offset": offset,
        "length": len(text),
        "chunk": text[offset:end],
        "next_offset": end if end < len(text) else None,
    }


def _chunk_end(text: str, offset: int) -> int:
    end = min(len(text), offset + CHUNK_CHARS)
    if len(to_json(text[offset:end])) <= CHUNK_JSON_BUDGET:
        return end
    # The whole chunk does not fit, so the loop stops before ``end``: count each character as JSON escapes it.
    cost, index = 2, offset  # 2: the quotes around the string
    while index < end and cost + _escaped_length(text[index]) <= CHUNK_JSON_BUDGET:
        cost += _escaped_length(text[index])
        index += 1
    return index


def _escaped_length(char: str) -> int:
    return _ESCAPED.get(char, 6 if char < " " else 1)


def record_field_chunk(ctx, arguments: dict) -> dict:
    """``get_record`` with ``field`` (and ``offset``): that field's value as ``get_record`` shows it, one chunk."""
    model, model_admin, request = open_admin(ctx, arguments, method="GET")
    require_permission(model_admin, request, "view")
    obj = load_object(model_admin, request, pk_arg(arguments))
    data = record_data(obj, model_admin, request)
    name = arguments.get("field")
    if not isinstance(name, str) or name not in data:
        raise ToolError(f"Give 'field' (one of: {', '.join(data)}) to read a long value in chunks with 'offset'.")
    text, kind = as_text(data[name])
    ctx.count_rows(1)
    about = {"model": model._meta.label, "pk": str(obj.pk), "field": name, "format": kind}
    return {**about, **chunk(text, offset_arg(arguments))}
