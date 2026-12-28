"""Undo must obtain route ownership before its page locks and recheck later metadata."""

import threading
from unittest import skipUnless
from unittest.mock import patch

from django.core.cache import cache
from django.db import connection
from django.test import TransactionTestCase

from apps.cms.models import CMSPage
from apps.cms.services.routing import route_write_locks
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.tests.dedicated_tools.pages.base import PageClientsMixin
from apps.mcp_server.tests.dedicated_tools.pages.locks import pending_call

from .races import RollbackRaceMixin, wait_for_rollback_lock


@skipUnless(connection.vendor == "postgresql", "requires independent PostgreSQL transactions")
class RollbackRouteOrderTests(RollbackRaceMixin, PageClientsMixin, TransactionTestCase):
    def test_undo_created_page_waits_for_route_writer_before_taking_page_lock(self):
        page, _ = self.draft("created", "rich_text", {"body_html": "Keep this text"})
        call = McpCallLog.objects.get(tool="cms_create_page")
        other, _ = self.draft("unrelated", "rich_text", {"body_html": "Other"}, meta_description="Keep metadata")
        other_before = self.read(other)
        cache.set("cms:page:/unrelated", {"unchanged": True})
        self.addCleanup(cache.delete, "cms:page:/unrelated")
        ready, resume = threading.Event(), threading.Event()
        backends = []
        acquire = route_write_locks._acquire_route_advisory_locks

        def pause_route_owner(routes):
            locked = acquire(routes)
            if not ready.is_set() and page.route in locked:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    backends.append(cursor.fetchone()[0])
                ready.set()
                if not resume.wait(timeout=12):
                    raise TimeoutError("Expected rollback to reach the route lock")
            return locked

        def write_metadata():
            # Normal CMSPage.save owns the routes before taking the page row lock.
            current = CMSPage.objects.get(pk=page.pk)
            current.meta_description = "A later Admin edit"
            current.save(update_fields=["meta_description", "updated_at"])

        with patch.object(route_write_locks, "_acquire_route_advisory_locks", side_effect=pause_route_owner):
            with pending_call() as write, pending_call() as undo:
                writer = write(write_metadata)
                try:
                    self.assertTrue(ready.wait(timeout=8))
                    rollback = undo(lambda: self.rollback(call))
                    wait_for_rollback_lock(backends[0], rollback)
                finally:
                    resume.set()
                writer.result(timeout=15)
                status, notices = rollback.result(timeout=15)
        self.assertEqual(status, 302, notices)
        self.assertTrue(any("Not rolled back" in message for message in notices), notices)
        call.refresh_from_db()
        self.assertIsNone(call.rolled_back_at)
        self.assertFalse(call.changes.filter(rolled_back_at__isnull=False).exists())
        current = self.read(page)
        page.refresh_from_db()
        self.assertEqual(current["meta_description"], "A later Admin edit")
        self.assertEqual(page.meta_description, current["meta_description"])
        self.assertEqual(page.blocks.get().data, current["blocks"][0]["data"])
        self.assertEqual(self.read(other), other_before)
        self.assertEqual(cache.get("cms:page:/unrelated"), {"unchanged": True})
