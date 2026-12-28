"""Control the rollback/merge interleavings with independent PostgreSQL connections."""

import threading
import time
from contextlib import contextmanager

from django.contrib.admin.models import LogEntry
from django.contrib.messages import get_messages
from django.db import connection
from django.db.models.signals import post_save
from django.test import Client
from django.urls import reverse

from apps.cms.models import CMSBlock, CMSEmbedWidget, Sponsor
from apps.event.models import CurrentProjectSchedule
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.tests.dedicated_tools.pages.base import sponsor_pair
from apps.mcp_server.tests.dedicated_tools.pages.locks import pending_call
from apps.mcp_server.tests.helpers import decide


def wait_for_rollback_lock(pid, future):
    """Require the competing request to be waiting for this rollback's connection."""
    until = time.monotonic() + 8
    with connection.cursor() as cursor:
        while time.monotonic() < until:
            cursor.execute("SELECT pg_stat_clear_snapshot()")
            cursor.execute(
                "SELECT 1 FROM pg_stat_activity WHERE datname = current_database() AND %s = ANY(pg_blocking_pids(pid))",
                [pid],
            )
            if cursor.fetchone():
                return
            if future.done():
                raise AssertionError(f"Request finished before the expected wait: {future.result()!s}")
            time.sleep(0.02)
    raise AssertionError("Timed out waiting for the competing request to reach the rollback lock")


@contextmanager
def paused_restore(page, *, detects_first):
    ready, resume = threading.Event(), threading.Event()
    backends = []

    def pause(sender, instance, raw, **kwargs):
        if raw and instance.page_id == page.pk:
            with connection.cursor() as cursor:
                if detects_first:
                    cursor.execute("SET LOCAL deadlock_timeout='150ms'")
                cursor.execute("SELECT pg_backend_pid()")
                backends.append(cursor.fetchone()[0])
            ready.set()
            if not resume.wait(timeout=12):
                raise TimeoutError("Expected the competing request")

    post_save.connect(pause, sender=CMSBlock)
    try:
        yield ready, resume, backends
    finally:
        resume.set()
        post_save.disconnect(pause, sender=CMSBlock)


class RollbackRaceMixin:
    def approve_merge(self, arguments):
        decide(self.ok(self.full, "execute_admin_operation", **arguments), self.admin)

    def rollback(self, call):
        browser = Client(raise_request_exception=False)
        browser.force_login(self.admin)
        url = reverse("admin:mcp_server_mcpcalllog_roll_back_call", args=[call.pk])
        reply = browser.post(url)
        return reply.status_code, [str(m) for m in get_messages(reply.wsgi_request)]

    def run_race(self, page, call, competing, *, detects_first=False):
        snapshots = list(call.changes.values_list("before", "after"))
        history = LogEntry.objects.filter(object_id=str(page.pk)).count()
        with paused_restore(page, detects_first=detects_first) as (ready, resume, backends):
            with pending_call() as restore, pending_call() as other:
                rollback = restore(lambda: self.rollback(call))
                try:
                    self.assertTrue(ready.wait(timeout=8))
                    request = other(competing)
                    wait_for_rollback_lock(backends[0], request)
                finally:
                    resume.set()
                status, notices = rollback.result(timeout=15)
                result = request.result(timeout=15)
        self.assertEqual(status, 302, notices)
        self.assertTrue(any("Rolled back cms_update_block" in m for m in notices), notices)
        call.refresh_from_db()
        self.assertIsNotNone(call.rolled_back_at)
        self.assertEqual(list(call.changes.values_list("before", "after")), snapshots)
        self.assertFalse(call.changes.exclude(rolled_back_at=call.rolled_back_at).exists())
        self.assertEqual(LogEntry.objects.filter(object_id=str(page.pk)).count(), history + 1)
        current = self.read(page)
        stored = page.blocks.get()
        self.assertEqual(stored.data, current["blocks"][0]["data"])
        self.assertEqual(stored.admin_label, current["blocks"][0]["admin_label"])
        self.assertEqual(current["updated_at"], type(page).objects.get(pk=page.pk).updated_at.isoformat())
        return result, stored, current

    def check_merge(self, *, detects_first):
        target, source, arguments = sponsor_pair()
        page, _ = self.draft("partner-page", "sponsor_custom_wall", {"sponsor_ids": [target]})
        self.ok(
            self.writer,
            "cms_update_block",
            slug=page.slug,
            block_id=str(page.blocks.get().pk),
            data_patch={"sponsor_ids": [source]},
            admin_label="New label",
        )
        call = McpCallLog.objects.get(tool="cms_update_block")
        self.approve_merge(arguments)
        (result, refused), stored, current = self.run_race(
            page,
            call,
            lambda: self.full.call_json("execute_admin_operation", arguments),
            detects_first=detects_first,
        )
        self.assertTrue(refused, result)
        self.assertIn("fresh preview", result)
        self.assertNotIn("internal error", result)
        self.assertNotIn("Check external effects", result)
        self.assertTrue(Sponsor.objects.filter(pk=source).exists())
        self.assertEqual(stored.data["sponsor_ids"], [target])
        self.assertEqual(stored.admin_label, "")
        version = current["updated_at"]
        # A new decision sees the rollback and can complete normally without rewriting this wall.
        self.approve_merge(arguments)
        self.assertEqual(self.ok(self.full, "execute_admin_operation", **arguments)["merged"], 1)
        self.assertFalse(Sponsor.objects.filter(pk=source).exists())
        self.assertEqual(self.read(page)["updated_at"], version)
        self.assertEqual(self.read(page)["blocks"][0]["data"], stored.data)

    def check_schedule(self):
        schedule = CurrentProjectSchedule.objects.create(name="Disposable schedule", is_active=False)
        CMSEmbedWidget.objects.create(
            widget_type="app_route",
            app_route="/schedule",
            slug="calendar",
            admin_label="Calendar",
        )
        page, _ = self.draft(
            "pinned",
            "embed_widget",
            {"slug": "calendar", "schedule_id": str(schedule.pk), "heading": "Original"},
        )
        self.ok(
            self.writer,
            "cms_update_block",
            slug=page.slug,
            block_id=str(page.blocks.get().pk),
            data_patch={"heading": "Updated"},
        )
        call = McpCallLog.objects.get(tool="cms_update_block")
        # Schedule deletion is prohibited through both Admin and MCP. Trigger the cleanup with the ORM.
        _, stored, current = self.run_race(page, call, schedule.delete, detects_first=True)
        self.assertEqual(stored.data, {"slug": "calendar", "heading": "Original"})
        self.assertNotIn("schedule_id", current["blocks"][0]["data"])
