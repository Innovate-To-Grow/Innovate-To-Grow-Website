"""Check that a declared route resolves to something the live Admin can actually offer.

This audits a full-consent staff profile without executing workflows. Request-specific access,
per-form grants, job configuration and records still govern discovery at call time.
"""

from django.contrib import admin
from django.core.exceptions import PermissionDenied

from ...tools.admin.bridge.exposure import NO_JOBS, split_actions
from ...tools.admin.bridge.form_only import is_settable
from ...tools.core import FULL, READ, PermissionDeniedError, get_tool
from ..files.exports import DOWNLOADS
from ..framework.registry import OPERATIONS
from .registry import CONDITIONAL_ADDS, sample_request


def check_access(row, target, ma):
    if row.kind == "model" and row.name == "view":
        if target.access != READ:
            yield f"Missing read capability: {row.model}"
    elif target.access == READ:
        yield f"Write routed to read tool: {row.model}.{row.name}"
    if row.kind == "list edit":
        for field in ma.list_editable:
            if not is_settable(ma.model, field):
                yield f"Changelist edit blocked: {row.model}.{field}"
    if row.name == "export_data":
        if row.path not in DOWNLOADS or not target.schema["properties"]["columns"]["items"]["enum"]:
            yield f"No export columns: {row.model}"


def unavailable(rows):
    request = sample_request()
    registry = {model._meta.label: ma for model, ma in admin.site._registry.items()}
    actions = {}
    for row in rows:
        if row.kind not in {"action", "model", "list edit"} or row.path.startswith("Admin/"):
            continue
        ma = registry[row.model]
        target = OPERATIONS.get(row.path) or get_tool(row.path)
        if not target:
            continue  # report.gaps identifies unregistered paths
        if row.kind == "action" and row.path == "run_admin_action":
            if row.model not in actions:
                actions[row.model] = split_actions(ma, request)
            offered, held = actions[row.model]
            if row.name not in offered and held.get(row.name, (None, ""))[1] != NO_JOBS:
                yield f"Action withheld by MCP: {row.model}.{row.name}"
        yield from check_access(row, target, ma)

    yield from check_adapters(registry, request)


def check_adapters(registry, request):
    for op in OPERATIONS.values():
        if op.model not in registry:
            continue
        if op.access == FULL and not op.allowed(request.mcp_context.connection):
            yield f"Unreachable grant: {op.name}"
        try:
            op.admin(request.mcp_context)
        except (PermissionDenied, PermissionDeniedError):
            # The synthetic user has no form grants. Those actions are checked with real grants in parity tests.
            if op.actions and op.model == "dynamic_forms.DynamicFormResponse":
                continue
            if not (op.permission == "add" and op.model in CONDITIONAL_ADDS):
                yield f"Admin permission blocks adapter: {op.name}"
