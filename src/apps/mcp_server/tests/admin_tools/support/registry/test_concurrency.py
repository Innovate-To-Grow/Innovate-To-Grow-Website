"""Exercise the production database's locking behavior using distinct client connections."""

from concurrent.futures import ThreadPoolExecutor
from queue import SimpleQueue
from threading import Barrier

from django.db import connections
from django.test import TransactionTestCase, skipUnlessDBFeature

from apps.mcp_server.models import McpApproval, McpCallLog
from apps.mcp_server.services.tools.core import ToolError, approvals
from apps.mcp_server.services.tools.core.context import ToolContext
from apps.mcp_server.tests.helpers import make_admin, make_connection


@skipUnlessDBFeature("has_select_for_update")
class ConcurrentReviewTests(TransactionTestCase):
    def test_two_simultaneous_requests_share_one_decision_and_only_one_can_execute(self):
        owner = make_admin()
        grant = make_connection(owner)
        tool = "execute_admin_operation"
        arguments = {"operation": "projects.publish_all"}
        gate = Barrier(2, timeout=15)

        def simultaneous(fn):
            def worker():
                try:
                    call = McpCallLog.objects.create(actor=owner, connection=grant, tool=tool, status="approval")
                    ctx = ToolContext(grant, owner, None, call)
                    gate.wait()
                    return fn(ctx)
                finally:
                    connections.close_all()

            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(worker) for _ in range(2)]
                return [f.result(timeout=30) for f in futures]

        requests = simultaneous(
            lambda ctx: approvals.request(ctx, tool, arguments, reasons=["Publish"], preview=arguments)
        )
        self.assertEqual(requests[0]["approval_id"], requests[1]["approval_id"])
        only = McpApproval.objects.get()

        def approve(ctx):
            return approvals.decide(McpApproval.objects.get(pk=only.pk), by=ctx.user, approve=True)

        self.assertEqual(sum(simultaneous(approve)), 1)
        only.refresh_from_db()

        def attempt(ctx):
            try:
                ctx.claim(only)
                return ctx.call.pk
            except ToolError as exc:
                self.assertIn("used", str(exc))
                return None

        successful = [pk for pk in simultaneous(attempt) if pk is not None]
        only.refresh_from_db()
        self.assertEqual(successful, [only.execution_call_id])
        self.assertEqual(only.status, McpApproval.Status.USED)

        another = {**arguments, "parameters": {}}
        simultaneous(lambda ctx: approvals.request(ctx, tool, another, reasons=["Publish"], preview=another))
        pending = McpApproval.objects.get(status=McpApproval.Status.PENDING)

        decisions = SimpleQueue()
        decisions.put(True)
        decisions.put(False)

        def conflict(ctx):
            allow = decisions.get_nowait()
            return allow, approvals.decide(McpApproval.objects.get(pk=pending.pk), by=ctx.user, approve=allow)

        winners = [allow for allow, decided in simultaneous(conflict) if decided]
        pending.refresh_from_db()
        self.assertEqual(winners, [pending.status == McpApproval.Status.APPROVED])
