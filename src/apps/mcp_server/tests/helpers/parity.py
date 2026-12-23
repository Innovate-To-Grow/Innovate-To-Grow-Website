"""CI checks real audited successes. Shared handler line coverage alone cannot distinguish registered adapters."""

from django.db import transaction
from django.db.models.signals import post_save

from apps.core.tests.runner import ProjectTestRunner
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.services.operations.framework.registry import OPERATIONS
from apps.mcp_server.services.operations.inventory.registry import inventory
from apps.mcp_server.services.tools.core import READ, all_tools

RECORD_WRITES = {"create_record", "update_record", "delete_record"}
CATALOG = {"list_admin_actions", "list_admin_capabilities"}
RECORD_READS = {"describe_model", "search_records", "get_record", "get_record_history"}
BY_MODEL = RECORD_WRITES | CATALOG | RECORD_READS | {"run_admin_action"}


def expected_calls():
    for tool in all_tools():
        yield tool.name
    for name, op in OPERATIONS.items():
        path = "preview_admin_operation" if op.access == READ else "execute_admin_operation"
        yield f"{path} {name}"
    with transaction.atomic():
        rows = inventory()
        transaction.set_rollback(True)
    for row in rows:
        if row.kind == "action" and row.path == "run_admin_action":
            yield f"run_admin_action {row.model.lower()} {row.name}"
        if row.kind == "model" and row.name == "view":
            for tool in CATALOG | (RECORD_READS if row.path == "get_record" else set()):
                yield f"{tool} {row.model.lower()}"
        if row.kind == "model" and row.path in RECORD_WRITES:
            yield f"{row.path} {row.model.lower()}"


def successful_calls(call):
    if call.status != McpCallLog.Status.SUCCESS:
        return
    yield call.tool
    args = call.arguments
    if call.tool in {"execute_admin_operation", "preview_admin_operation"}:
        yield f"{call.tool} {args.get('operation')}"
    if call.tool in BY_MODEL:
        model = str(args.get("model")).lower()
        yield f"{call.tool} {model}" + (f" {args.get('action')}" if call.tool == "run_admin_action" else "")


class AdminParityRunner(ProjectTestRunner):
    """Use with the complete, single-process mcp_server suite on the test database."""

    def run_suite(self, suite, **kwargs):
        expected = set(expected_calls())
        pending = expected.copy()

        def observe(sender, instance, created, **kwargs):
            if not created:
                pending.difference_update(successful_calls(instance))

        post_save.connect(observe, sender=McpCallLog)
        try:
            result = super().run_suite(suite, **kwargs)
        finally:
            post_save.disconnect(observe, sender=McpCallLog)
        if result.wasSuccessful():
            if pending:
                raise AssertionError(
                    "Missing successful MCP audit records in parity tests:\n" + "\n".join(sorted(pending))
                )
            self.log(f"Verified {len(expected)} MCP tool, adapter, CRUD and action cases from successful call logs.")
        return result
