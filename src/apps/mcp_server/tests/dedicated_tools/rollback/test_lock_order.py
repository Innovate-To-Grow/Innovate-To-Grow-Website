"""Rollback must lock the page before blocks, as merges and schedule cleanup do."""

from unittest import skipUnless

from django.db import connection
from django.test import TransactionTestCase

from apps.mcp_server.tests.dedicated_tools.pages.base import PageClientsMixin

from .races import RollbackRaceMixin


@skipUnless(connection.vendor == "postgresql", "requires independent PostgreSQL transactions")
class RollbackLockOrderTests(RollbackRaceMixin, PageClientsMixin, TransactionTestCase):
    def test_approved_merge_waits_for_rollback_without_deadlocking(self):
        self.check_merge(detects_first=False)

    def test_rollback_is_not_a_deadlock_victim(self):
        self.check_merge(detects_first=True)

    def test_schedule_detachment_waits_for_rollback_and_keeps_its_restored_heading(self):
        self.check_schedule()
