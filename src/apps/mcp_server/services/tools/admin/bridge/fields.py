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

from ....audit.policies import NOT_SECRET
from .exposure import is_exposed_target, is_source_field


def is_not_secret(model, name: str) -> bool:
    """Whether ``name`` is one of the few fields the secret-name rule matches that hold no secret (``NOT_SECRET``:
    the site's CSS design tokens). Records show them; writes still go through the admin form's own fields."""
    return name in NOT_SECRET.get(model._meta.label_lower, ())


def is_name_denied(model, name: str, *, write: bool = False) -> bool:
    """Whether ``name`` (a model field, its ``attname`` or a form-only field) is hidden from MCP."""
    name = str(name)
    if not write and is_not_secret(model, name):
        return False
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


def readable_fields(model) -> list[models.Field]:
    """safe_orm's readable concrete fields plus the model's ``NOT_SECRET`` ones, in model order."""
    if not NOT_SECRET.get(model._meta.label_lower):
        return safe_model_fields(model, write=False)
    return [
        field
        for field in model._meta.fields
        if is_not_secret(model, field.name) or not is_field_denied(field, write=False)
    ]


def not_secret_values(obj) -> dict:
    """The values of ``obj``'s ``NOT_SECRET`` fields, which safe_orm's serializer leaves out."""
    return {
        field_output_name(field): field_value(obj, field)
        for field in type(obj)._meta.fields
        if is_not_secret(type(obj), field.name)
    }


def safe_field_map(model) -> dict[str, models.Field]:
    """Readable concrete fields by output name (``semester_id`` for a foreign key) and by plain name."""
    mapping = {}
    for field in readable_fields(model):
        mapping[field_output_name(field)] = field
        mapping.setdefault(field.name, field)
    return mapping


def output_names(model) -> list[str]:
    """Readable concrete field names as records show them, in model order."""
    return [field_output_name(field) for field in readable_fields(model)]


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
