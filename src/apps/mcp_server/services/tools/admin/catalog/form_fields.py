"""Describing an admin form's fields so an AI can fill them: type, value format, choices, help text.

The description comes from the admin's own form (``get_form``), not the model, because that is what a write is
validated against: the admin may hide fields, add form-only ones, narrow choices or relabel them.
"""

import json

from django import forms
from django.utils.html import strip_tags

MAX_CHOICES = 100

# How each form field type wants its JSON value (checked in order: subclasses first).
_FORMATS = (
    (forms.NullBooleanField, "true, false or null"),
    (forms.BooleanField, "true or false"),
    (forms.ModelMultipleChoiceField, "list of pks of the related records"),
    (forms.ModelChoiceField, "pk of the related record"),
    (forms.MultipleChoiceField, "list of choice values"),
    (forms.SplitDateTimeField, "ISO 8601 datetime, e.g. 2026-05-01T18:30:00 (site time zone unless an offset)"),
    (forms.DateTimeField, "ISO 8601 datetime, e.g. 2026-05-01T18:30:00"),
    (forms.DateField, "date, YYYY-MM-DD"),
    (forms.TimeField, "time, HH:MM[:SS]"),
    (forms.JSONField, "any JSON value (object, list, ...)"),
    (forms.FileField, "file upload: not supported over MCP"),
    (forms.IntegerField, "whole number"),
    (forms.DecimalField, "number"),
    (forms.FloatField, "number"),
)


def describe_form_field(name: str, field: forms.Field) -> dict:
    entry = {
        "name": name,
        "label": str(field.label or name),
        "type": type(field).__name__,
        "format": _format(field),
        "required": bool(field.required),
    }
    if field.help_text:
        entry["help_text"] = strip_tags(str(field.help_text))
    if isinstance(field, forms.ModelChoiceField):
        entry["related_model"] = field.queryset.model._meta.label
        entry["choices_note"] = "Give the related record's pk; find it with search_records on related_model."
    elif isinstance(field, forms.ChoiceField):
        entry.update(_choices(field))
    initial = _static_initial(field)
    if initial is not None:
        entry["initial"] = initial
    return entry


def _format(field) -> str:
    for kind, text in _FORMATS:
        if isinstance(field, kind):
            return text
    return "text"


def _choices(field) -> dict:
    flat = []
    for value, label in field.choices:
        if isinstance(label, list | tuple):  # an optgroup: (group label, [(value, label), ...])
            flat.extend({"value": v, "label": str(text)} for v, text in label)
        elif value not in ("", None):
            flat.append({"value": value, "label": str(label)})
    result = {"choices": flat[:MAX_CHOICES]}
    if len(flat) > MAX_CHOICES:
        result["choices_truncated"] = len(flat)
    return result


def _static_initial(field):
    """The field's initial value when it is a plain JSON value (a callable default is computed per form)."""
    initial = field.initial
    if initial is None or callable(initial):
        return None
    try:
        json.dumps(initial)
    except TypeError:
        return str(initial)
    return initial
