from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry

from apps.mail.models import EmailCampaign
from apps.mcp_server.services.audit.rollback import rollback_call
from apps.mcp_server.tests.helpers import make_admin
from apps.projects.models import Project, Semester

from .base import RollbackCase


def _set_year(year):
    def mutate(obj):
        obj.year = year
        obj.save()

    return mutate


class RollbackRestoresRowsTest(RollbackCase):
    def test_a_created_row_and_its_child_are_removed(self):
        semester = self.semester()
        project = self.project(semester)
        self.record_create(semester, project)

        result = rollback_call(self.call, actor=self.admin)

        self.assertTrue(result["rolled_back"])
        self.assertEqual(result["conflicts"], [])
        self.assertEqual([step["action"] for step in result["restored"]], ["removed", "removed"])
        self.assertEqual(result["restored"][0]["model"], "projects.project")
        self.assertFalse(Semester.objects.exists())
        self.assertFalse(Project.objects.exists())
        entries = LogEntry.objects.filter(action_flag=DELETION)
        self.assertEqual(entries.count(), 2)
        self.assertEqual(entries.first().change_message, f"Rolled back MCP call {self.call.pk} (update_record)")

    def test_an_updated_row_gets_its_old_values_back(self):
        semester = self.semester()
        self.record_update(semester, _set_year(2030))

        result = rollback_call(self.call, actor=self.admin)

        semester.refresh_from_db()
        self.assertEqual((semester.year, semester.label), (2024, "2024-2 Fall"))
        self.assertEqual(result["restored"][0]["action"], "restored")
        self.assertTrue(LogEntry.objects.filter(action_flag=CHANGE, object_id=str(semester.pk)).exists())
        self.call.refresh_from_db()
        self.assertIsNotNone(self.call.rolled_back_at)
        self.assertEqual(self.call.rolled_back_by, self.admin)
        self.assertIsNotNone(self.call.changes.get().rolled_back_at)
        self.assertFalse(self.call.can_roll_back)

    def test_a_deleted_row_is_recreated_with_its_cascaded_children(self):
        semester = self.semester()
        project = self.project(semester)
        semester_pk = semester.pk
        self.record_delete(semester)
        self.assertFalse(Project.objects.exists())

        result = rollback_call(self.call, actor=self.admin)

        self.assertEqual([step["action"] for step in result["restored"]], ["recreated", "recreated"])
        self.assertEqual(Project.objects.get(pk=project.pk).semester_id, semester_pk)
        self.assertEqual(Semester.objects.get(pk=semester_pk).label, "2024-2 Fall")
        self.assertEqual(LogEntry.objects.filter(action_flag=ADDITION).count(), 2)

    def test_many_to_many_members_are_restored(self):
        first, second = make_admin("first@example.com"), make_admin("second@example.com")
        campaign = EmailCampaign.objects.create(subject="Hello")
        campaign.selected_members.set([first])

        def mutate(obj):
            obj.selected_members.set([second])

        self.record_update(campaign, mutate)

        rollback_call(self.call, actor=self.admin)

        self.assertEqual(list(campaign.selected_members.all()), [first])

    def test_a_child_row_the_update_added_is_removed(self):
        semester = self.semester()

        def mutate(obj):
            obj.year = 2030
            obj.save()
            self.project(obj, "Added inline")

        pending = self.ctx.begin_change("update", "projects.semester", [semester], object_pk=semester.pk)
        mutate(semester)
        self.ctx.finish_change(pending, [semester, *Project.objects.all()])

        result = rollback_call(self.call, actor=self.admin)

        self.assertEqual([step["action"] for step in result["restored"]], ["removed", "restored"])
        self.assertFalse(Project.objects.exists())

    def test_several_changes_to_one_row_roll_back_to_the_first_state(self):
        semester = self.semester()
        self.record_update(semester, _set_year(2030))
        self.record_update(semester, _set_year(2031))

        result = rollback_call(self.call, actor=self.admin)

        self.assertTrue(result["rolled_back"])
        semester.refresh_from_db()
        self.assertEqual(semester.year, 2024)

    def test_a_row_already_gone_is_skipped_when_removing(self):
        semester = self.semester()
        project = self.project(semester)
        self.record_create(semester, project)
        project.delete()

        result = rollback_call(self.call, actor=self.admin, force=True)

        self.assertTrue(result["rolled_back"])
        self.assertEqual(len(result["restored"]), 1)
        self.assertEqual([c["reason"] for c in result["conflicts"]], ["deleted since the call"])
