"""Bulk activate/deactivate use QuerySet.update, so they must schedule the member sheet sync themselves (s01-05)."""

from unittest.mock import MagicMock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from apps.authn.admin.members.member.helpers import activate_members, deactivate_members
from apps.authn.tests.services.members.sheet_sync.test_schedule_member_sync import _enable_config
from apps.core.models import BackgroundJob

Member = get_user_model()


@override_settings(BACKGROUND_JOBS_ENABLED=True)
class BulkActionsScheduleSyncTests(TestCase):
    def setUp(self):
        _enable_config()
        self.admin = Member.objects.create_superuser(password="StrongPass123!", first_name="A", last_name="B")
        self.member = Member.objects.create_user(password="StrongPass123!", is_active=True)
        BackgroundJob.objects.all().delete()
        self.request = MagicMock(user=self.admin)

    def _queue(self):
        return BackgroundJob.objects.filter(kind="authn.member_sheet_sync", status=BackgroundJob.Status.PENDING)

    def test_deactivate_enqueues_a_sync_and_bumps_updated_at(self):
        before = Member.objects.get(pk=self.member.pk).updated_at
        deactivate_members(MagicMock(), self.request, Member.objects.filter(pk=self.member.pk))
        self.assertTrue(self._queue().exists())
        self.assertGreater(Member.objects.get(pk=self.member.pk).updated_at, before)

    def test_activate_enqueues_a_sync(self):
        Member.objects.filter(pk=self.member.pk).update(is_active=False)
        BackgroundJob.objects.all().delete()
        activate_members(MagicMock(), self.request, Member.objects.filter(pk=self.member.pk))
        self.assertTrue(self._queue().exists())
