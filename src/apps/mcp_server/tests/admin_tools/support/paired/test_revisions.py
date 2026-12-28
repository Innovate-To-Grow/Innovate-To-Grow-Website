"""A reviewer approves the data under the selection, including changes that leave the labels intact."""

from unittest.mock import patch

from apps.authn.models import ContactEmail
from apps.event.tests.helpers import make_member
from apps.mail.models import EmailCampaign
from apps.mcp_server.services.audit.revisions import review_rows
from apps.mcp_server.services.audit.snapshots import rows_for_delete
from apps.mcp_server.tests.helpers import decide
from apps.projects.models import Project

from .. import make_project, make_semester
from ..workflows import EXECUTE, WorkflowTests, args


class RelatedRevisionTests(WorkflowTests):
    def test_delete_rechecks_child_values_even_when_labels_do_not_change(self):
        semester = make_semester()
        project = make_project(semester)
        params = {"model": "projects.Semester", "pk": str(semester.pk)}
        decide(self.ok("delete_record", params), self.admin)
        old = rows_for_delete([semester])
        Project.objects.filter(pk=project.pk).update(abstract="New research")
        self.assertEqual(review_rows(old, lock=True), {"stale_cascade": True})
        self.assertIn("reviewed data changed", self.fails("delete_record", params))
        self.assertEqual(Project.objects.get(pk=project.pk).abstract, "New research")
        self.approved("delete_record", params)
        self.assertFalse(Project.objects.exists())

    def test_inline_snapshot_is_checked_against_the_locked_row(self):
        semester = make_semester()
        project = make_project(semester)
        previous = review_rows([semester, project], lock=False)
        self.assertEqual(previous, review_rows([semester, project], lock=True))
        Project.objects.filter(pk=project.pk).update(abstract="Updated between collection and the row lock")
        self.assertEqual(review_rows([semester, project], lock=True), {"stale_rows": True})
        project.refresh_from_db()
        self.assertNotEqual(previous, review_rows([semester, project], lock=True))

    def test_publication_is_bound_to_every_project_even_above_the_rollback_limit(self):
        semester = make_semester(is_published=False)
        projects = [make_project(semester, team_number=str(n)) for n in range(4)]
        action = {"model": "projects.Semester", "pks": [str(semester.pk)], "action": "publish_selected"}
        with patch("apps.mcp_server.services.audit.snapshots.MAX_SNAPSHOT_ROWS", 1):
            for call in [("run_admin_action", action), (EXECUTE, args("projects.publish_all"))]:
                with self.subTest(tool=call[0]):
                    decide(self.ok(*call), self.admin)
                    # Change the content, without changing the parent or the row count.
                    last = Project.objects.filter(pk__in=[p.pk for p in projects]).last()
                    Project.objects.filter(pk=last.pk).update(abstract=call[0])
                    self.assertIn("reviewed data changed", self.fails(*call))
        semester.refresh_from_db()
        self.assertFalse(semester.is_published)

    def test_action_rechecks_membership_even_without_a_timestamp_change(self):
        campaign = EmailCampaign.objects.create(subject="News", body="Hello")
        parameters = {"model": "mail.EmailCampaign", "action": "revoke_login_links_action", "pks": [str(campaign.pk)]}
        decide(self.ok("run_admin_action", parameters), self.admin)
        campaign.selected_members.add(make_member())
        self.assertIn("reviewed data changed", self.fails("run_admin_action", parameters))
        self.assertEqual(EmailCampaign.objects.count(), 1)

    def test_bulk_delete_includes_rows_outside_the_rollback_ledger(self):
        contact = ContactEmail.objects.create(
            member=make_member(), email_address="new@example.org", email_type="secondary"
        )
        data = args("authn.ContactEmail.delete_selected", pks=[str(contact.pk)])
        pending = self.ok(EXECUTE, data)
        ContactEmail.objects.filter(pk=contact.pk).update(verified=True)
        self.assertIn("reviewed data changed", self.finish(pending, EXECUTE, data, fail=True))
        self.assertTrue(ContactEmail.objects.filter(pk=contact.pk).exists())
