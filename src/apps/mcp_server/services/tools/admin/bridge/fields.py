"""Field-level safety: which names a tool may show, filter on or write.

The rules are safe_orm's (``is_field_denied``: secret-looking names, account-elevation fields, binary and file
columns) so MCP never shows what the assistant hides. Admin forms can carry names that are not model
fields (a confirmation checkbox, a password pair); those are judged by name alone.
"""

from django.core.exceptions import FieldDoesNotExist
from django.db import models

from apps.core.services.db_tools.safe_orm import (
    DENIED_FIELD_NAMES,
    SENSITIVE_FIELD_RE,
    field_output_name,
    is_field_denied,
    json_safe,
    safe_model_fields,
)

from .exposure import is_exposed_target, is_source_field


def is_name_denied(model, name: str, *, write: bool = False) -> bool:
    """Whether ``name`` (a model field, its ``attname`` or a form-only field) is hidden from MCP."""
    name = str(name)
    if name in DENIED_FIELD_NAMES or SENSITIVE_FIELD_RE.search(name):
        return True
    if write and is_source_field(model, name):
        return True
    try:
        field = model._meta.get_field(name)
    except FieldDoesNotExist:
        return False
    if not isinstance(field, models.Field):
        return False  # a reverse relation: no column of its own
    return is_field_denied(field, write=write)


def safe_field_map(model) -> dict[str, models.Field]:
    """Readable concrete fields by output name (``semester_id`` for a foreign key) and by plain name."""
    mapping = {}
    for field in safe_model_fields(model, write=False):
        mapping[field_output_name(field)] = field
        mapping.setdefault(field.name, field)
    return mapping


def output_names(model) -> list[str]:
    """Readable concrete field names as records show them, in model order."""
    return [field_output_name(field) for field in safe_model_fields(model, write=False)]


def field_value(obj, field: models.Field):
    """The JSON-safe stored value of ``field`` (a foreign key gives the related pk)."""
    return json_safe(getattr(obj, field_output_name(field), None))


def safe_m2m_fields(model) -> list[models.Field]:
    """Many-to-many fields a record may show as pk lists: not denied, and not pointing at a denied model."""
    return [
        field
        for field in model._meta.many_to_many
        if not is_field_denied(field, write=False) and is_exposed_target(field.related_model)
    ]
