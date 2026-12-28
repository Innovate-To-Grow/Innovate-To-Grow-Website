"""JSON picks and schedule pins must stay consistent with the version MCP reads and writes."""

import json
from unittest import skipUnless

from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase

from apps.cms.models import CMSEmbedWidget, CMSPage, Sponsor
from apps.event.models import CurrentProjectSchedule
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.services.audit.rollback import RollbackError, rollback_call
from apps.mcp_server.tests.helpers import decide

from .base import PageClientsMixin, sponsor_pair
from .locks import pending_call, wait_for_db_lock


class WallRollbackTests(PageClientsMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.target, self.source, self.merge = sponsor_pair()
        self.page, _ = self.draft("rollback-wall", "sponsor_custom_wall", {"sponsor_ids": [self.source]})

    def edit_wall(self):
        self.ok(
            self.writer,
            "cms_update_block",
            slug=self.page.slug,
            block_id=str(self.page.blocks.get().pk),
            data_patch={"sponsor_ids": [self.target]},
        )
        return McpCallLog.objects.get(tool="cms_update_block")

    def merge_sponsors(self):
        decide(self.ok(self.full, "execute_admin_operation", **self.merge), self.admin)
        self.assertEqual(self.ok(self.full, "execute_admin_operation", **self.merge)["merged"], 1)
        self.assertFalse(Sponsor.objects.filter(pk=self.source).exists())

    def test_rollback_after_merge_refuses_deleted_picks_even_when_forced(self):
        call = self.edit_wall()
        self.merge_sponsors()
        before = self.read(self.page)
        self.assertEqual(before["blocks"][0]["data"]["sponsor_ids"], [self.target])
        for force in (False, True):
            with self.assertRaisesMessage(RollbackError, "sponsor no longer exists"):
                rollback_call(call, actor=self.admin, force=force)
            call.refresh_from_db()
            self.assertIsNone(call.rolled_back_at)
            self.assertFalse(call.changes.filter(rolled_back_at__isnull=False).exists())
            self.assertEqual(self.read(self.page), before)
            self.assertEqual(self.page.blocks.get().data["sponsor_ids"], [self.target])

    def test_rollback_can_still_restore_a_live_sponsor(self):
        self.assertTrue(rollback_call(self.edit_wall(), actor=self.admin)["rolled_back"])
        self.assertEqual(self.read(self.page)["blocks"][0]["data"]["sponsor_ids"], [self.source])
        self.assertEqual(self.page.blocks.get().data["sponsor_ids"], [self.source])

    def test_failed_restore_of_a_deleted_page_also_undoes_the_recreated_parent(self):
        decide(self.ok(self.full, "cms_delete_page", slug=self.page.slug), self.admin)
        self.ok(self.full, "cms_delete_page", slug=self.page.slug)
        call = McpCallLog.objects.get(tool="cms_delete_page", status=McpCallLog.Status.SUCCESS)
        self.merge_sponsors()
        with self.assertRaisesMessage(RollbackError, "sponsor no longer exists"):
            rollback_call(call, actor=self.admin)
        self.assertFalse(CMSPage.objects.filter(pk=self.page.pk).exists())
        result, refused = self.reader.call_json("cms_get_page", {"slug": self.page.slug})
        self.assertTrue(refused, result)
        call.refresh_from_db()
        self.assertIsNone(call.rolled_back_at)


class SchedulePageMixin(PageClientsMixin):
    def setUp(self):
        super().setUp()
        self.schedule = CurrentProjectSchedule.objects.create(name="Disposable program", is_active=False)
        CMSEmbedWidget.objects.create(
            widget_type="app_route", app_route="/schedule", slug="review-schedule", admin_label="Schedule"
        )
        self.page, _ = self.draft(
            "with-schedule", "embed_widget", {"slug": "review-schedule", "schedule_id": str(self.schedule.pk)}
        )


class SchedulePinTests(SchedulePageMixin, TestCase):
    def test_full_grant_cannot_delete_schedule(self):
        result, error = self.full.call_json(
            "delete_record", {"model": "event.CurrentProjectSchedule", "pk": str(self.schedule.pk)}
        )
        self.assertTrue(error)
        self.assertIn("I2G Admin does not allow you to delete this Current Project and Schedule.", result)
        self.assertTrue(CurrentProjectSchedule.objects.filter(pk=self.schedule.pk).exists())
        self.assertEqual(self.read(self.page)["blocks"][0]["data"]["schedule_id"], str(self.schedule.pk))

    def test_deleting_a_schedule_advances_the_page_version(self):
        before = self.read(self.page)
        self.assertEqual(before["blocks"][0]["data"]["schedule_id"], str(self.schedule.pk))
        self.schedule.delete()  # Independent ORM write. MCP cannot delete the schedule.
        after = self.read(self.page)
        self.page.refresh_from_db()
        self.assertNotIn("schedule_id", after["blocks"][0]["data"])
        self.assertNotIn("schedule_id", self.page.blocks.get().data)
        self.assertNotEqual(before["updated_at"], after["updated_at"])
        self.assertEqual(self.page.updated_at.isoformat(), after["updated_at"])

    def test_schedule_detach_between_chunks_rejects_a_shorter_but_parseable_replay(self):
        body = "ABCD" * 19500
        self.ok(
            self.writer,
            "cms_insert_block",
            slug=self.page.slug,
            block={"block_type": "rich_text", "data": {"body_html": body}},
        )
        first = self.read(self.page, blocks_as_json=True, offset=0)
        self.assertIsNotNone(first["next_offset"])
        self.schedule.delete()
        last = self.read(self.page, blocks_as_json=True, offset=first["next_offset"])
        self.assertIsNone(last["next_offset"])
        self.assertLess(last["length"], first["length"])
        # Losing the schedule_id before the boundary moves part of the later text into the first chunk.
        mixed = json.loads(first["chunk"] + last["chunk"])[1]
        self.assertLess(len(mixed["data"]["body_html"]), len(body))
        result, refused = self.writer.call_json(
            "cms_update_block",
            {
                "slug": self.page.slug,
                "block_id": mixed["id"],
                "expected_updated_at": first["updated_at"],
                "admin_label": "Approved",
                "data": mixed["data"],
            },
        )
        self.assertTrue(refused, result)
        self.assertIn("changed since you read it", result)
        self.assertNotEqual(first["updated_at"], last["updated_at"])
        stored = self.page.blocks.get(block_type="rich_text")
        self.assertEqual(stored.data["body_html"], body)
        self.assertEqual(stored.admin_label, "")
        reread = self.all_blocks(self.page)
        self.assertNotIn("schedule_id", reread[0]["data"])
        self.assertEqual(reread[1]["data"], stored.data)


@skipUnless(connection.vendor == "postgresql", "requires PostgreSQL row locks")
class SchedulePinConcurrencyTests(SchedulePageMixin, TransactionTestCase):
    def test_deletion_rechecks_the_pin_after_waiting_for_a_page_edit(self):
        replacement = CurrentProjectSchedule.objects.create(name="Next program", is_active=False)
        with pending_call() as submit:
            with transaction.atomic():
                CMSPage.objects.select_for_update().get(pk=self.page.pk)
                deletion = submit(self.schedule.delete)
                wait_for_db_lock(deletion)
                edit = self.ok(
                    self.writer,
                    "cms_update_block",
                    slug=self.page.slug,
                    block_id=str(self.page.blocks.get().pk),
                    data_patch={"schedule_id": str(replacement.pk), "heading": "New program"},
                )
            deletion.result(timeout=12)
        current = self.read(self.page)
        self.assertEqual(current["updated_at"], edit["page"]["updated_at"])
        data = current["blocks"][0]["data"]
        self.assertEqual(data["schedule_id"], str(replacement.pk))
        self.assertEqual(data["heading"], "New program")
        self.assertEqual(self.page.blocks.get().data, data)
