from unittest import mock

from django.db.models import ProtectedError

from apps.mcp_server.models import McpCallLog, McpChange
from apps.mcp_server.services.audit.rollback import RollbackError, rollback_call
from apps.mcp_server.tests.helpers import make_admin
from apps.projects.admin import SemesterAdmin
from apps.projects.models import Semester

from .base import RollbackCase, new_call


def _relabel(obj):
    obj.year = 2030
    obj.save()


class RollbackConflictTest(RollbackCase):
    def test_a_later_edit_is_a_conflict_and_nothing_changes(self):
        semester = self.semester()
        change = self.record_update(semester, _relabel)
        Semester.objects.filter(pk=semester.pk).update(label="Edited later", is_published=True)

        result = rollback_call(self.call, actor=self.admin)

        self.assertFalse(result["rolled_back"])
        self.assertEqual(result["restored"], [])
        conflict = result["conflicts"][0]
        self.assertEqual(conflict["reason"], "changed since the call")
        self.assertEqual(conflict["fields"], ["is_published", "label"])
        self.assertEqual(conflict["change"], str(change.pk))
        self.assertEqual(conflict["object"], "2024-2 Fall")
        semester.refresh_from_db()
        self.assertEqual(semester.label, "Edited later")
        self.call.refresh_from_db()
        self.assertTrue(self.call.can_roll_back)

    def test_force_overwrites_the_later_edit(self):
        semester = self.semester()
        self.record_update(semester, _relabel)
        Semester.objects.filter(pk=semester.pk).update(label="Edited later")

        result = rollback_call(self.call, actor=self.admin, force=True)

        self.assertTrue(result["rolled_back"])
        self.assertEqual(len(result["conflicts"]), 1)
        semester.refresh_from_db()
        self.assertEqual(semester.year, 2024)

    def test_only_a_timestamp_difference_is_no_conflict(self):
        semester = self.semester()
        self.record_update(semester, _relabel)
        semester.refresh_from_db()
        semester.save()

        self.assertTrue(rollback_call(self.call, actor=self.admin)["rolled_back"])

    def test_a_deleted_row_recreated_later_is_a_conflict(self):
        semester = self.semester()
        semester_pk = semester.pk
        self.record_delete(semester)
        Semester.objects.create(pk=semester_pk, year=2030, season=1)

        result = rollback_call(self.call, actor=self.admin)

        self.assertEqual(result["conflicts"][0]["reason"], "recreated since the call deleted it")
        self.assertEqual(Semester.objects.get(pk=semester_pk).year, 2030)


class RollbackRefusalTest(RollbackCase):
    def test_calls_that_cannot_be_rolled_back_are_refused(self):
        cases = [
            ({"reversibility": McpCallLog.Reversibility.IRREVERSIBLE}, "cannot be undone"),
            ({"reversibility": McpCallLog.Reversibility.NONE}, "changed nothing"),
            ({"status": McpCallLog.Status.ERROR}, "succeeded"),
        ]
        for extra, text in cases:
            with self.subTest(extra=extra):
                call = new_call(self.connection, self.admin, **extra)
                with self.assertRaisesMessage(RollbackError, text):
                    rollback_call(call, actor=self.admin)

    def test_a_second_rollback_is_refused(self):
        self.record_update(self.semester(), _relabel)
        rollback_call(self.call, actor=self.admin)

        with self.assertRaisesMessage(RollbackError, "already rolled back"):
            rollback_call(self.call, actor=self.admin)

    def test_a_partly_reversible_call_can_be_rolled_back(self):
        McpCallLog.objects.filter(pk=self.call.pk).update(reversibility=McpCallLog.Reversibility.PARTIAL)
        self.call.refresh_from_db()
        self.record_update(self.semester(), _relabel)

        self.assertTrue(rollback_call(self.call, actor=self.admin)["rolled_back"])

    def test_only_an_admin_may_roll_back(self):
        self.record_update(self.semester(), _relabel)
        former = make_admin("former@example.com")
        former.is_staff = False
        former.save()

        with self.assertRaisesMessage(RollbackError, "Only an Admin"):
            rollback_call(self.call, actor=former)

    def test_the_admin_permission_of_each_row_is_checked(self):
        semester = self.semester()
        self.record_update(semester, _relabel)

        with mock.patch.object(SemesterAdmin, "has_change_permission", return_value=False):
            with self.assertRaisesMessage(RollbackError, "does not allow you to change this semester"):
                rollback_call(self.call, actor=self.admin)

        semester.refresh_from_db()
        self.assertEqual(semester.year, 2030)

    def test_add_and_delete_permissions_are_checked(self):
        semester = self.semester()
        self.record_create(semester)
        with mock.patch.object(SemesterAdmin, "has_delete_permission", return_value=False):
            with self.assertRaisesMessage(RollbackError, "delete this semester"):
                rollback_call(self.call, actor=self.admin)

        other = new_call(self.connection, self.admin, tool="delete_record")
        self.ctx.call = other
        self.record_delete(semester)
        with mock.patch.object(SemesterAdmin, "has_add_permission", return_value=False):
            with self.assertRaisesMessage(RollbackError, "add this semester"):
                rollback_call(other, actor=self.admin)

    def test_a_protected_row_stops_the_rollback(self):
        semester = self.semester()
        self.record_create(semester)
        error = ProtectedError("Cannot delete: referenced by projects.", set())

        with mock.patch.object(Semester, "delete", side_effect=error):
            with self.assertRaisesMessage(RollbackError, "still in use"):
                rollback_call(self.call, actor=self.admin)

    def test_a_snapshot_of_a_removed_model_is_refused(self):
        McpChange.objects.create(
            call=self.call,
            operation="update",
            model_label="gone.model",
            after=[{"model": "gone.model", "pk": "1", "fields": {}}],
            before=[{"model": "gone.model", "pk": "1", "fields": {}}],
        )

        with self.assertRaisesMessage(RollbackError, "no longer exists"):
            rollback_call(self.call, actor=self.admin)

    def test_a_snapshot_that_no_longer_fits_is_refused(self):
        semester = self.semester()
        change = self.record_update(semester, _relabel)
        change.before[0]["fields"]["year"] = "not a year"
        change.save()

        with self.assertRaisesMessage(RollbackError, "no longer fits"):
            rollback_call(self.call, actor=self.admin, force=True)
