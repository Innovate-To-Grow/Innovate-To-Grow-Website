"""Deterministic trace from every registered model to its implementation, form and list settings."""

import sys
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.contrib import admin
from django.forms import ModelForm

from apps.mcp_server.models import McpConnection

from ...tools.core import all_tools
from ..framework.registry import OPERATIONS
from ..protected.records import COLUMNS, EXTRA_COLUMNS, columns
from .registry import sample_request


def source(cls):
    if cls is ModelForm:
        return "Django ModelForm"
    module = cls.__module__
    if module.startswith("apps."):
        root = Path(settings.BASE_DIR).resolve()
        path = Path(sys.modules[module].__file__).resolve().relative_to(root)
        return f"[{cls.__name__}](../../src/{path.as_posix()})"
    return f"`{module}.{cls.__name__}`"


def names(items):
    values = []
    for item in items or ():
        if isinstance(item, tuple):
            item = item[0]
        item = getattr(item, "parameter_name", None) or getattr(item, "__name__", item)
        values.append(f"`{item}`")
    return ", ".join(values) or "—"


def grant_summary():
    yield "## Server discovery by grant"
    yield ""
    yield (
        "For this server version, compare the authenticated `tools/list` response with `whoami`. "
        "The last column counts workflows that pass the grant check alone. Admin permissions, record state "
        "and operation-specific checks can further reduce that number."
    )
    yield ""
    yield "| Access | Delivery | Sheet sync | Advertised tools | Named workflows allowed by grant |"
    yield "| --- | --- | --- | --- | --- |"
    for level, delivery, sheets in [
        ("read", False, False),
        ("write", False, False),
        ("full", False, False),
        ("full", True, False),
        ("full", False, True),
        ("full", True, True),
    ]:
        grant = McpConnection(access_level=level, allow_delivery=delivery, allow_sheet_sync=sheets)
        count = sum(tool.available_to(grant) for tool in all_tools())
        allowed = sum(op.allowed(grant) for op in OPERATIONS.values())
        yield f"| {level} | {'yes' if delivery else 'no'} | {'yes' if sheets else 'no'} | {count} | {allowed} |"
    yield ""


def index():
    yield from grant_summary()
    request = sample_request()
    yield "## Admin implementation index"
    yield ""
    yield (
        "Each row links to the registered class and its base forms. The field tables below reflect the "
        "generated forms. Individual objects, hidden fields and the active grant can narrow the list. "
        "Use `describe_model` or `describe_admin_capability` to inspect the current choices and permissions."
    )
    yield ""
    yield "| Model | Admin class | Form classes | Search | Filters | Default ordering |"
    yield "| --- | --- | --- | --- | --- | --- |"
    for model, ma in sorted(admin.site._registry.items(), key=lambda pair: pair[0]._meta.label):
        forms = [ma.form]
        if getattr(ma, "add_form", None) and ma.add_form not in forms:
            forms.append(ma.add_form)
        search = names(ma.get_search_fields(request))
        filters = names(ma.get_list_filter(request))
        order = names(ma.get_ordering(request) or model._meta.ordering)
        yield (
            f"| {model._meta.label} | {source(type(ma))} | {', '.join(map(source, forms))} | "
            f"{search} | {filters} | {order} |"
        )
    yield ""
    yield "## Protected record details"
    yield ""
    yield (
        "Use the named workflow in this table with an optional `pk`. The result always includes the primary key. "
        "With a specific ID, follow the returned `admin_url` while signed in for the full detail permitted by Admin. "
        "Raw credentials, bearer material, private log text and provider errors stay outside these results."
    )
    yield ""
    yield (
        "Separate operations handle form answers and grants, export progress, ticket threads, import reviews, "
        "provider checks, delivery reports and job status. See the workflow catalog and browser steps for each model."
    )
    yield ""
    yield "| Workflow | Returned columns in addition to pk |"
    yield "| --- | --- |"
    for label in sorted(COLUMNS):
        yield f"| `{label}.records` | {names((*columns(apps.get_model(label)), *EXTRA_COLUMNS.get(label, ())))} |"
    yield ""
