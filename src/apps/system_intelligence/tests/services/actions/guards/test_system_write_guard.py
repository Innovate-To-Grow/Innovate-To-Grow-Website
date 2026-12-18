"""The assistant's record writes can't take another admin's export or queue background jobs.

Each of these tables was writable by a proposed record write, approved by its own proposer with only the model
permission checked, while its admin is read-only (or, for exports, private to their owner):

* ``system_intelligence.SystemIntelligenceExport``: the download authorizes on ``created_by``;
* ``core.BackgroundJob``: the worker runs whatever kind and payload a row names.
"""

import json

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.core.models import BackgroundJob
from apps.event.tests.helpers import make_admin, make_superuser
from apps.system_intelligence.models import ChatConversation, SystemIntelligenceActionRequest, SystemIntelligenceExport
from apps.system_intelligence.services import actions
from apps.system_intelligence.services.actions.orm import serialize_model_instance

from .test_authn_write_guard import acting_as

Action = SystemIntelligenceActionRequest


class SystemWriteGuardTestCase(TestCase):
    # noinspection PyPep8Naming,PyAttributeOutsideInit
    def setUp(self):
        cache.clear()
        self.other_admin = make_superuser(email="other-admin@example.com")

    @staticmethod
    def stored_update(user, obj, changes):
        """A pending update as an earlier proposal would have stored it (before these tables were denied)."""
        return Action.objects.create(
            conversation=ChatConversation.objects.create(created_by=user),
            created_by=user,
            action_type=Action.ACTION_DB_UPDATE,
            target_app_label=obj._meta.app_label,
            target_model=obj._meta.object_name,
            target_pk=str(obj.pk),
            payload={"changes": changes},
            before_snapshot=serialize_model_instance(obj, write=True),
        )

    def assert_refused(self, error, label):
        self.assertEqual(str(error.exception), f"Write access is not allowed for {label}.")


class ExportTests(SystemWriteGuardTestCase):
    def test_another_admins_export_cannot_be_taken_over(self):
        admin = make_admin(email="admin@example.com")
        export = SystemIntelligenceExport.objects.create(
            conversation=ChatConversation.objects.create(created_by=self.other_admin),
            created_by=self.other_admin,
            title="Members",
            filename="members.xlsx",
            file="system_intelligence/exports/members.xlsx",
        )
        with acting_as(admin), self.assertRaises(actions.ActionRequestError) as error:
            actions.propose_db_update(
                "system_intelligence", "SystemIntelligenceExport", str(export.pk), {"created_by_id": str(admin.pk)}
            )
        action = self.stored_update(admin, export, {"created_by_id": str(admin.pk)})
        with self.assertRaises(actions.ActionRequestError):
            actions.approve_action_request(action.pk, admin)

        self.assert_refused(error, "system_intelligence.SystemIntelligenceExport")
        export.refresh_from_db()
        self.assertEqual(export.created_by, self.other_admin)
        self.client.force_login(admin)
        response = self.client.get(reverse("admin:system_intelligence_export_download", args=[export.pk]))
        self.assertEqual(response.status_code, 404)


class BackgroundJobTests(SystemWriteGuardTestCase):
    def test_jobs_can_be_read_but_not_queued_or_rewritten(self):
        admin = make_admin(email="admin@example.com")
        failed = BackgroundJob.objects.create(
            kind="authn.member_sheet_sync", dedupe_key="sheet", status=BackgroundJob.Status.FAILED
        )
        notification = {
            "kind": "authn.notification_email",
            "dedupe_key": "any",
            "payload": {"recipient": "someone@example.com", "subject": "Hello", "template": "any"},
        }
        with acting_as(admin):
            with self.assertRaises(actions.ActionRequestError) as queued:
                actions.propose_db_create("core", "BackgroundJob", notification)
            with self.assertRaises(actions.ActionRequestError) as retried:
                actions.propose_db_update("core", "BackgroundJob", str(failed.pk), {"status": "pending"})
            record = json.loads(actions.get_record("core", "BackgroundJob", str(failed.pk)))

        for error in (queued, retried):
            self.assert_refused(error, "core.BackgroundJob")
        failed.refresh_from_db()
        self.assertEqual(failed.status, BackgroundJob.Status.FAILED)
        self.assertEqual(BackgroundJob.objects.count(), 1)
        self.assertEqual(record["kind"], "authn.member_sheet_sync")
