"""The admin search box limited to fields MCP may read, so ``query`` cannot probe a hidden value.

A ``search_fields`` entry such as ``"session_key"`` or ``"conversation__ip_hash"`` would let an AI learn a hidden
value one character at a time (does any row contain "a"? "ab"?). Each entry is walked hop by hop the way Django's
``construct_search`` does and dropped when a hop is a denied name or reaches a model MCP never shows.
``search_records`` searches with what is left and ``describe_model`` lists the same fields.
"""

import copy

from django.core.exceptions import FieldDoesNotExist

from ..bridge.exposure import is_exposed_target
from ..bridge.fields import is_name_denied


def safe_search_fields(model, model_admin, request) -> list[str]:
    """The admin's search fields (``get_search_fields``) whose every hop MCP may read."""
    return [str(item) for item in model_admin.get_search_fields(request) or [] if _is_safe(model, str(item))]


def safe_search_admin(model_admin, fields: list[str]):
    """A shallow copy of ``model_admin`` that searches ``fields`` only (also through an overridden
    ``get_search_fields`` or ``get_search_results`` that asks for them)."""
    clone = copy.copy(model_admin)
    clone.search_fields = tuple(fields)
    clone.get_search_fields = lambda request: tuple(fields)
    return clone


def _is_safe(model, entry: str) -> bool:
    current, previous = model, None
    for part in entry.lstrip("^=@").split("__"):
        if part == "pk":
            part = current._meta.pk.name
        try:
            field = current._meta.get_field(part)
        except FieldDoesNotExist:
            # A trailing lookup (``name__exact``) is fine; an unknown name is not searched.
            return previous is not None and previous.get_lookup(part) is not None
        if is_name_denied(current, part):
            return False
        if field.is_relation:
            related = field.related_model
            if related is None or not is_exposed_target(related):
                return False
            current = related
        previous = field
    return True
