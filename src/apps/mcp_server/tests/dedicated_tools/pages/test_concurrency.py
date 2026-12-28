"""Real PostgreSQL interleavings of CMS reads, edits and approved merges through /mcp."""

import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from unittest import skipUnless

from django.db import connection, connections, transaction
from django.test import TransactionTestCase

from apps.cms.models import CMSPage, Sponsor, SponsorYear
from apps.mcp_server.models import McpCallLog
from apps.mcp_server.services.audit.rollback import RollbackError, rollback_call
from apps.mcp_server.tests.helpers import decide

from .base import PageClientsMixin


@contextmanager
def pending_call():
    """Allow independent requests to commit on different PostgreSQL connections."""

    def run(fn):
        try:
            return fn()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as pool:
        yield lambda fn: pool.submit(run, fn)


def wait_for_db_lock(future):
    """Verify that the expected request actually waits for this transaction."""
    until = time.monotonic() + 8
    with connection.cursor() as cursor:
        while time.monotonic() < until:
            cursor.execute("SELECT pg_stat_clear_snapshot()")
            cursor.execute(
                "SELECT 1 FROM pg_stat_activity "
                "WHERE datname = current_database() AND pg_backend_pid() = ANY(pg_blocking_pids(pid))"
            )
            if cursor.fetchone() is not None:
                return
            if future.done():
                raise AssertionError(f"Request finished before the expected wait: {str(future.result())[:160]}")
            time.sleep(0.02)
    raise AssertionError("Timed out waiting for PostgreSQL to confirm the blocked request")


@skipUnless(connection.vendor == "postgresql", "requires PostgreSQL locks and read committed isolation")
class PageConcurrencyTests(PageClientsMixin, TransactionTestCase):
    def test_merge_does_not_abandon_a_wall_that_adds_the_source_while_waiting(self):
        sponsors = [Sponsor.objects.create(name=n) for n in ("Keep", "Merge", "Other")]
        for sponsor in sponsors:
            SponsorYear.objects.create(sponsor=sponsor, year=2026)
        target, source, other = [str(s.pk) for s in sponsors]
        a, _ = self.draft("a-existing", "sponsor_custom_wall", {"sponsor_ids": [source]})
        b, _ = self.draft("z-new", "sponsor_custom_wall", {"sponsor_ids": [other]})
        args = {"operation": "sponsor.merge", "parameters": {"pks": [target, source], "target": target}}
        proposal = self.ok(self.full, "execute_admin_operation", **args)
        decide(proposal, self.admin)
        with pending_call() as submit:
            with transaction.atomic():
                CMSPage.objects.select_for_update().get(pk=a.pk)
                merge = submit(lambda: self.full.call_json("execute_admin_operation", args))
                wait_for_db_lock(merge)
                old = self.read(b)
                edit = self.ok(
                    self.writer,
                    "cms_update_block",
                    slug=b.slug,
                    block_id=old["blocks"][0]["id"],
                    data_patch={"sponsor_ids": [other, source]},
                    expected_updated_at=old["updated_at"],
                )
                self.assertFalse(edit["warnings"])
                self.assertTrue(Sponsor.objects.filter(pk=source).exists())
            result, refused = merge.result(timeout=12)
        wall = self.read(b)
        ids = wall["blocks"][0]["data"]["sponsor_ids"]
        self.assertEqual(ids, b.blocks.get().data["sponsor_ids"])
        self.assertTrue(refused, result)
        self.assertIn("reviewed data changed", result)
        self.assertTrue(Sponsor.objects.filter(pk=source).exists())
        self.assertEqual(ids, [other, source])
        self.assertEqual(edit["page"]["updated_at"], wall["updated_at"])
        self.assertEqual(self.read(a)["blocks"][0]["data"]["sponsor_ids"], [source])

        # A fresh review sees both pages and advances both versions on success.
        decide(self.ok(self.full, "execute_admin_operation", **args), self.admin)
        self.assertEqual(self.ok(self.full, "execute_admin_operation", **args)["merged"], 1)
        self.assertFalse(Sponsor.objects.filter(pk=source).exists())
        for page, expected, version in (
            (a, [target], a.updated_at.isoformat()),
            (b, [other, target], wall["updated_at"]),
        ):
            saved = self.read(page)
            self.assertNotEqual(saved["updated_at"], version)
            self.assertEqual(saved["blocks"][0]["data"]["sponsor_ids"], expected)
            self.assertEqual(page.blocks.get().data["sponsor_ids"], expected)

    def test_same_version_chunks_never_return_a_mixture_of_two_edits(self):
        page, _ = self.draft("version-read", "rich_text", {"body_html": "A" * 78000})
        first = self.read(page, blocks_as_json=True, offset=0)
        self.assertIsNotNone(first["next_offset"])
        with pending_call() as submit:
            with transaction.atomic():
                # Delay the reader's block query until the edit commits. All changes go through MCP.
                with connection.cursor() as cursor:
                    cursor.execute("LOCK TABLE cms_cmsblock IN ACCESS EXCLUSIVE MODE")
                self.ok(
                    self.writer,
                    "cms_update_block",
                    slug=page.slug,
                    block_id=str(page.blocks.get().pk),
                    data_patch={"body_html": "B" * 78000},
                    expected_updated_at=first["updated_at"],
                )
                request = {"slug": page.slug, "blocks_as_json": True, "offset": first["next_offset"]}
                second = submit(lambda: self.reader.call_json("cms_get_page", request))
                wait_for_db_lock(second)
            last, refused = second.result(timeout=12)
        self.assertEqual(page.blocks.get().data["body_html"].count("B"), 78000)
        self.assertEqual(self.all_blocks(page)[0]["data"]["body_html"].count("B"), 78000)
        self.assertTrue(refused)
        self.assertIn("changed during this read", last)
        self.assertIn("offset 0", last)
        message, error = self.writer.call_json(
            "cms_replace_blocks",
            {"slug": page.slug, "blocks": [], "expected_updated_at": first["updated_at"]},
        )
        self.assertTrue(error, "A stale page replacement must also be refused")
        self.assertIn("changed since you read it", message)

    def test_uncommitted_first_wall_prevents_deleting_its_sponsor(self):
        target, source = [str(Sponsor.objects.create(name=name).pk) for name in ("Keep", "Merge")]
        args = {"operation": "sponsor.merge", "parameters": {"pks": [target, source], "target": target}}
        decide(self.ok(self.full, "execute_admin_operation", **args), self.admin)
        # No wall exists at preview time. The new wall is still invisible to the merge's SELECT.
        with pending_call() as submit, transaction.atomic():
            wall, _ = self.draft("first-wall", "sponsor_custom_wall", {"sponsor_ids": [source]})
            result, refused = submit(lambda: self.full.call_json("execute_admin_operation", args)).result(timeout=12)
            self.assertTrue(refused, result)
            self.assertIn("fresh preview", result)
        self.assertTrue(Sponsor.objects.filter(pk=source).exists())
        self.assertEqual(self.read(wall)["blocks"][0]["data"]["sponsor_ids"], [source])

    def test_rollback_cannot_restore_a_pick_while_its_sponsor_is_being_merged(self):
        target, source = [str(Sponsor.objects.create(name=name).pk) for name in ("Keep", "Merge")]
        wall, _ = self.draft("rollback", "sponsor_custom_wall", {"sponsor_ids": [source]})
        self.ok(
            self.writer,
            "cms_update_block",
            slug=wall.slug,
            block_id=str(wall.blocks.get().pk),
            data_patch={"sponsor_ids": [target]},
        )
        call = McpCallLog.objects.get(tool="cms_update_block")
        args = {"operation": "sponsor.merge", "parameters": {"pks": [target, source], "target": target}}
        decide(self.ok(self.full, "execute_admin_operation", **args), self.admin)
        with pending_call() as submit, transaction.atomic():
            self.assertEqual(self.ok(self.full, "execute_admin_operation", **args)["merged"], 1)
            with self.assertRaisesMessage(RollbackError, "Sponsors are being merged"):
                submit(lambda: rollback_call(call, actor=self.admin)).result(timeout=12)
        call.refresh_from_db()
        self.assertIsNone(call.rolled_back_at)
        self.assertEqual(wall.blocks.get().data["sponsor_ids"], [target])
        self.assertEqual(self.read(wall)["blocks"][0]["data"]["sponsor_ids"], [target])

    def test_merge_protects_picks_until_commit_but_allows_other_page_edits(self):
        target, source, unrelated = [str(Sponsor.objects.create(name=name).pk) for name in ("Keep", "Merge", "Other")]
        wall, _ = self.draft("custom", "sponsor_custom_wall", {"sponsor_ids": [source]})
        other, _ = self.draft("plain", "rich_text", {"body_html": "Before"})
        unaffected, _ = self.draft("unrelated", "sponsor_custom_wall", {"sponsor_ids": [unrelated]})
        args = {"operation": "sponsor.merge", "parameters": {"pks": [target, source], "target": target}}
        decide(self.ok(self.full, "execute_admin_operation", **args), self.admin)
        add = {"slug": other.slug, "block": {"block_type": "sponsor_custom_wall", "data": {"sponsor_ids": [source]}}}
        edit = {"slug": other.slug, "block_id": str(other.blocks.get().pk), "data_patch": {"body_html": "After"}}
        with pending_call() as submit, transaction.atomic():
            self.assertEqual(self.ok(self.full, "execute_admin_operation", **args)["merged"], 1)
            # The editor still sees the old sponsor until commit. Neither path may save its ID.
            for tool, params in (("cms_insert_block", add), ("cms_duplicate_page", {"slug": wall.slug})):
                message, refused = submit(lambda tool=tool, params=params: self.writer.call_json(tool, params)).result(
                    timeout=12
                )
                self.assertTrue(refused, message)
                self.assertIn("Sponsors are being merged", message)
            submit(lambda: self.ok(self.writer, "cms_update_block", **edit)).result(timeout=12)
            submit(lambda: self.ok(self.writer, "cms_duplicate_page", slug=unaffected.slug)).result(timeout=12)
        self.assertFalse(CMSPage.objects.filter(slug="custom-copy").exists())
        copy = CMSPage.objects.get(slug="unrelated-copy")
        self.assertEqual(self.read(copy)["blocks"][0]["data"]["sponsor_ids"], [unrelated])
        self.assertEqual(other.blocks.count(), 1)
        self.assertEqual(self.read(other)["blocks"][0]["data"]["body_html"], "After")
        self.assertEqual(self.read(wall)["blocks"][0]["data"]["sponsor_ids"], [target])
