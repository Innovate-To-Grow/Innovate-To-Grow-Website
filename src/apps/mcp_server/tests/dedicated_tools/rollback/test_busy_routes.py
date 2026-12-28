"""Route-sensitive rollback must give a retry when a metadata writer already owns its page."""

import threading
from unittest import skipUnless
from unittest.mock import patch

from django.db import connection
from django.test import TransactionTestCase

from apps.cms.models import CMSPage, RouteRedirect
from apps.cms.services.routing import route_write_locks
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.tests.helpers import decide

from ..pages.base import PageClientsMixin
from ..pages.locks import pending_call
from .races import RollbackRaceMixin


@skipUnless(connection.vendor == "postgresql", "requires independent PostgreSQL transactions")
class BusyRouteRollbackTests(RollbackRaceMixin, PageClientsMixin, TransactionTestCase):
    def check_busy(self, *, undo_route_move):
        page, _ = self.draft("busy", "rich_text", {"body_html": "Keep"})
        call = McpCallLog.objects.get(tool="cms_create_page")
        if undo_route_move:
            for fields in ({"status": "published"}, {"route": "/moved"}):
                args = {"page_id": str(page.pk), "fields": fields}
                decide(self.ok(self.full, "cms_update_page", **args), self.admin)
                self.ok(self.full, "cms_update_page", **args)
            call = McpCallLog.objects.filter(tool="cms_update_page", status=McpCallLog.Status.SUCCESS).latest(
                "created_at"
            )
            page.refresh_from_db()
            self.assertTrue(
                RouteRedirect.objects.filter(source_path="/busy", destination_path="/moved", is_active=True).exists()
            )
        ready, resume = threading.Event(), threading.Event()
        acquire = route_write_locks._acquire_route_advisory_locks

        def pause_metadata(routes):
            if not ready.is_set() and page.route in routes:
                ready.set()
                if not resume.wait(timeout=12):
                    raise TimeoutError("Expected rollback to return a retry")
            return acquire(routes)

        # cms_update_page already owns the parent before its model save takes route advisories.
        args = {"page_id": str(page.pk), "fields": {"meta_description": "A concurrent metadata edit"}}
        client = self.full if undo_route_move else self.writer
        if undo_route_move:
            decide(self.ok(client, "cms_update_page", **args), self.admin)
        with patch.object(route_write_locks, "_acquire_route_advisory_locks", side_effect=pause_metadata):
            with pending_call() as write, pending_call() as undo:
                writer = write(lambda: client.call_json("cms_update_page", args))
                try:
                    self.assertTrue(ready.wait(timeout=8))
                    status, notices = undo(lambda: self.rollback(call)).result(timeout=8)
                finally:
                    resume.set()
                saved, refused = writer.result(timeout=15)
        self.assertFalse(refused, saved)
        self.assertEqual(status, 302, notices)
        self.assertTrue(
            any("Not rolled back" in message and "try again" in message.lower() for message in notices), notices
        )
        call.refresh_from_db()
        self.assertIsNone(call.rolled_back_at)
        self.assertFalse(call.changes.filter(rolled_back_at__isnull=False).exists())
        current = self.read(page)
        self.assertEqual(current["meta_description"], "A concurrent metadata edit")
        self.assertEqual(CMSPage.objects.get(pk=page.pk).meta_description, current["meta_description"])
        self.assertEqual(page.blocks.get().data, current["blocks"][0]["data"])
        self.assertEqual(current["route"], "/moved" if undo_route_move else "/busy")
        if undo_route_move:
            self.assertTrue(RouteRedirect.objects.get(source_path="/busy").is_active)

    def test_undo_created_page_can_retry_without_deadlocking_a_metadata_writer(self):
        self.check_busy(undo_route_move=False)

    def test_undo_route_move_can_retry_without_deadlocking_a_metadata_writer(self):
        self.check_busy(undo_route_move=True)
