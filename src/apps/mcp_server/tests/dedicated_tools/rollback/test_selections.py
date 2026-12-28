"""Undo unrelated wall edits without restoring a missing sponsor selection."""

from uuid import uuid4

from django.contrib.admin.models import LogEntry
from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse

from apps.cms.models import Sponsor
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.services.audit.rollback import RollbackError, rollback_call

from ..pages.base import PageClientsMixin


class WallSelectionRollbackTests(PageClientsMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.missing = str(uuid4())
        self.page, saved = self.draft("existing-wall", "sponsor_custom_wall", {"sponsor_ids": [self.missing]})
        self.assertIn("no sponsor has this id", str(saved["warnings"]))

    def change(self, **fields):
        return self.ok(
            self.writer,
            "cms_update_block",
            slug=self.page.slug,
            block_id=str(self.page.blocks.get().pk),
            expected_updated_at=self.read(self.page)["updated_at"],
            **fields,
        )

    def last_change(self, tool):
        return McpCallLog.objects.filter(tool=tool, status=McpCallLog.Status.SUCCESS).latest("created_at")

    def assert_wall(self, expected):
        block = next(b for b in self.read(self.page)["blocks"] if b["block_type"] == "sponsor_custom_wall")
        self.assertEqual(block["data"]["sponsor_ids"], expected)
        self.assertEqual(self.page.blocks.get(block_type="sponsor_custom_wall").data, block["data"])
        return block

    def rollback_label(self, *, force):
        before = self.read(self.page)
        self.change(admin_label="Fixed the label")
        call = self.last_change("cms_update_block")
        snapshot = call.changes.get()
        left = next(r for r in snapshot.before if r["model"] == "cms.cmsblock")
        right = next(r for r in snapshot.after if r["model"] == "cms.cmsblock")
        self.assertEqual(left["fields"]["data"], right["fields"]["data"])
        self.assertEqual(left["fields"]["sort_order"], right["fields"]["sort_order"])
        self.client.force_login(self.admin)
        url = reverse("admin:mcp_server_mcpcalllog_roll_back_call", args=[call.pk])
        response = self.client.post(url, {"force": "on"} if force else {})
        self.assertEqual(response.status_code, 302)
        messages = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertTrue(any(m.startswith("Rolled back cms_update_block") for m in messages), messages)
        call.refresh_from_db()
        self.assertIsNotNone(call.rolled_back_at)
        self.assertFalse(call.changes.filter(rolled_back_at__isnull=True).exists())
        after = self.read(self.page)
        self.assertEqual(after["blocks"], before["blocks"])
        self.assertNotEqual(after["updated_at"], before["updated_at"])
        self.assertEqual(self.page.blocks.get().admin_label, "")
        self.assertTrue(
            LogEntry.objects.filter(object_id=str(self.page.pk), change_message__contains=str(call.pk)).exists()
        )

    def test_label_only_rollback_keeps_the_existing_missing_selection(self):
        self.rollback_label(force=False)

    def test_forced_label_rollback_keeps_the_existing_missing_selection(self):
        self.rollback_label(force=True)

    def test_undo_text_insertion_restores_wall_order_with_its_existing_pick(self):
        before = self.read(self.page)
        self.ok(
            self.writer,
            "cms_insert_block",
            slug=self.page.slug,
            index=0,
            block={"block_type": "rich_text", "data": {"body_html": "<p>New</p>"}},
            expected_updated_at=before["updated_at"],
        )
        self.assertTrue(rollback_call(self.last_change("cms_insert_block"), actor=self.admin)["rolled_back"])
        self.assertEqual(self.read(self.page)["blocks"], before["blocks"])
        self.assertEqual(self.page.blocks.get().sort_order, 0)
        self.assert_wall([self.missing])

    def test_undo_pick_addition_preserves_the_existing_missing_pick(self):
        live = str(Sponsor.objects.create(name="Visible selection").pk)
        self.change(data_patch={"sponsor_ids": [self.missing, live]})
        call = self.last_change("cms_update_block")
        self.assertTrue(rollback_call(call, actor=self.admin)["rolled_back"])
        self.assert_wall([self.missing])

    def test_another_missing_selection_is_still_refused_even_when_forced(self):
        other = str(uuid4())
        self.change(data_patch={"sponsor_ids": [other]})
        call = self.last_change("cms_update_block")
        before = self.read(self.page)
        for force in (False, True):
            with self.assertRaisesMessage(RollbackError, "sponsor no longer exists"):
                rollback_call(call, actor=self.admin, force=force)
            call.refresh_from_db()
            self.assertIsNone(call.rolled_back_at)
            self.assertFalse(call.changes.filter(rolled_back_at__isnull=False).exists())
            self.assertEqual(self.read(self.page), before)
            self.assert_wall([other])

    def test_recreated_wall_cannot_restore_a_missing_pick_from_a_different_type(self):
        block = self.read(self.page)["blocks"][0]
        self.ok(
            self.writer,
            "cms_replace_blocks",
            slug=self.page.slug,
            blocks=[{"id": block["id"], "block_type": "rich_text", "data": {"body_html": "<p>Replaced</p>"}}],
            expected_updated_at=self.read(self.page)["updated_at"],
        )
        call = self.last_change("cms_replace_blocks")
        before = self.read(self.page)
        with self.assertRaisesMessage(RollbackError, "sponsor no longer exists"):
            rollback_call(call, actor=self.admin, force=True)
        self.assertEqual(self.read(self.page), before)
        self.assertEqual(self.page.blocks.get().block_type, "rich_text")
