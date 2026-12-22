"""JSON values → the POST data an admin form expects, so a tool write is validated exactly like a person's.

An AI sends natural JSON (``true``, ``["a", "b"]``, an ISO datetime, a nested object); the admin's widgets read
browser form encoding (a checkbox is present or absent, a datetime arrives as ``name_0`` date + ``name_1`` time, a
JSON field as text). Converting here keeps the form, its widgets and its ``clean`` methods the single judge of
validity, rather than a second validator that could drift from the admin.
"""

import json
from datetime import datetime, time

from django import forms
from django.core.exceptions import NON_FIELD_ERRORS
from django.utils.dateparse import parse_date, parse_datetime

from ...core import ToolError

_NULL_BOOLEAN = {True: "true", False: "false", None: "unknown"}


def to_form_data(form_fields: dict, values: dict) -> dict:
    """POST data for ``values`` (field name → JSON value) given the form's ``base_fields``."""
    data = {}
    for name, value in values.items():
        data.update(field_data(name, form_fields[name], value))
    return data


def shown_value(form, name: str):
    """The value the unbound ``form`` shows for ``name`` (the record's, or an initial the form sets in
    ``__init__``), as a person submitting the page untouched sends it back."""
    field = form.fields[name]
    value = form[name].value()
    return field.to_python(value) if isinstance(field, forms.BooleanField) else value


def current_data(form, skip) -> dict:
    """POST data that sends every field of the unbound ``form`` not in ``skip`` back with the value the page would
    show (``shown_value``), so a partial write leaves them as they are and the form's ``clean`` sees them. A file
    input sent empty keeps the stored file, so files are left out."""
    data = {}
    for name, field in form.fields.items():
        if name in skip or isinstance(field, forms.FileField):
            continue
        data.update(field_data(name, field, shown_value(form, name)))
    return data


def form_name(model, form_fields, name: str) -> str:
    """``semester_id`` → ``semester``: records show foreign keys by attname, forms by field name."""
    if name in form_fields:
        return name
    for field in model._meta.fields:
        if getattr(field, "attname", None) == name and field.name in form_fields:
            return field.name
    return name


def form_errors(form) -> dict:
    """Form errors as ``{field: [messages]}`` with ``non_field_errors`` for whole-form ones."""
    errors = {}
    for name, messages in form.errors.items():
        errors["non_field_errors" if name == NON_FIELD_ERRORS else name] = [str(m) for m in messages]
    return errors


def field_data(name: str, field: forms.Field, value) -> dict:
    """The POST keys and values one form field reads for ``value``."""
    if isinstance(field, forms.FileField):
        raise ToolError(f"'{name}' is a file upload; upload files in I2G Admin.")
    if isinstance(field, forms.BooleanField):
        return _boolean(name, field, value)
    if isinstance(field, forms.JSONField):
        return {name: value if isinstance(value, str) else json.dumps(value)}
    if isinstance(field, forms.MultipleChoiceField | forms.ModelMultipleChoiceField):
        return {name: _multiple(name, value)}
    if isinstance(field.widget, forms.MultiWidget):
        return _multi_widget(name, field.widget, value)
    if value is None:
        return {name: ""}
    if isinstance(value, dict | list):
        raise ToolError(f"'{name}' takes a single value, not {type(value).__name__}.")
    if isinstance(value, bool):
        return {name: "True" if value else "False"}
    return {name: value}


def _boolean(name: str, field: forms.BooleanField, value) -> dict:
    """A checkbox is sent only when ticked; a three-state select sends true / false / unknown."""
    if isinstance(field, forms.NullBooleanField):
        if not (value is None or isinstance(value, bool)):
            raise ToolError(f"'{name}' must be true, false or null.")
        return {name: _NULL_BOOLEAN[value]}
    if not isinstance(value, bool):
        raise ToolError(f"'{name}' must be true or false.")
    return {name: "on"} if value else {}


def _multiple(name: str, value) -> list:
    if value is None:
        return []
    if not isinstance(value, list) or any(isinstance(item, dict | list) for item in value):
        raise ToolError(f"'{name}' takes a list of values (ids for related records).")
    return [str(item) for item in value]


def _multi_widget(name: str, widget: forms.MultiWidget, value) -> dict:
    """Split ``value`` over the widget's sub-fields (``name_0``, ``name_1``) the way the widget renders it."""
    if isinstance(value, list):
        parts = value
    elif isinstance(value, datetime):
        parts = widget.decompress(value)
    elif value is None or isinstance(value, str):
        parts = widget.decompress(None if value is None else _parse_datetime(name, value))
    else:
        raise ToolError(f"'{name}' takes an ISO 8601 datetime string or a list of its parts.")
    if len(parts) != len(widget.widgets):
        raise ToolError(f"'{name}' needs {len(widget.widgets)} parts.")
    data = {}
    for suffix, subwidget, part in zip(widget.widgets_names, widget.widgets, parts, strict=True):
        data[name + suffix] = "" if part is None else subwidget.format_value(part)
    return data


def _parse_datetime(name: str, text: str) -> datetime:
    """An ISO datetime (or a bare date, meaning midnight) for a split date/time widget's ``decompress``."""
    try:
        parsed = parse_datetime(text)
        day = None if parsed else parse_date(text)
    except ValueError:
        parsed = day = None
    if parsed is None and day is None:
        raise ToolError(f"'{name}' must be an ISO 8601 datetime such as 2026-05-01T18:30:00.")
    return parsed or datetime.combine(day, time.min)
