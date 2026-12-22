"""run_admin_action: an action that always needs its own page or only downloads a file is refused before any approval,
with its reason (F-01, F-09, F-16, F-17); an action's own page fails cleanly, not with a crash (F-01: the fake request
now has SCRIPT_NAME); and the call returns the ids of the rows an action creates (F-24)."""

from unittest import mock

from django.contrib.admin.models import LogEntry
from django.http import HttpResponseRedirect

from apps.cms.models import Sponsor
from apps.mail.models import EmailCampaign
from apps.mcp_server.models import McpApproval
from apps.mcp_server.services.tools.admin.bridge import exposure
from apps.mcp_server.services.tools.admin.writes import action_response
from apps.projects.admin.semester import SemesterAdmin
from apps.projects.models import Project, Semester

from ..support import AdminToolTestCase, make_semester


def arguments(label, action, rows) -> dict:
    return {"model": label, "action": action, "pks": [str(row.pk) for row in rows]}


class WithheldActionTests(AdminToolTestCase):
    def setUp(self):
        super().setUp()
        self.semester = make_semester()
        self.sponsors = [Sponsor.objects.create(name="Acme"), Sponsor.objects.create(name="ACME Inc")]

    def test_file_and_own_page_actions_are_refused_before_an_approval_is_requested(self):
        cases = (
            ("projects.Semester", "export_data", [self.semester], "read rows with search_records"),
            ("cms.Sponsor", "merge_selected", self.sponsors, "choose the record to keep"),
            ("authn.Member", "export_members_to_excel", [self.admin], "only downloads a file"),
            ("authn.Member", "export_members_to_vcard", [self.admin], "only downloads a file"),
        )
        for label, action, rows, reason in cases:
            with self.subTest(action=action):
                message = self.fails("run_admin_action", arguments(label, action, rows))
                self.assertIn(f"No admin action '{action}' on {label} for you: ", message)
                self.assertIn(reason, message)
        self.assertFalse(McpApproval.objects.exists())
        self.assertEqual(Sponsor.objects.count(), 2)

    def test_an_actions_own_page_fails_cleanly_after_approval(self):
        """Offered again (as before this fix), both pages render from AdminSite.each_context: a clear refusal now."""
        offered = {name: reason for name, reason in exposure.ADMIN_PAGE_ACTIONS.items() if name != "export_data"}
        offered.pop("merge_selected")
        with (
            mock.patch.dict(exposure.ADMIN_PAGE_ACTIONS, offered, clear=True),
            mock.patch.object(
                exposure,
                "REVIEWED_ACTIONS",
                exposure.REVIEWED_ACTIONS | {("projects.semester", "export_data"), ("cms.sponsor", "merge_selected")},
            ),
        ):
            for call in (
                arguments("projects.Semester", "export_data", [self.semester]),
                arguments("cms.Sponsor", "merge_selected", self.sponsors),
            ):
                with self.subTest(action=call["action"]):
                    message = self.approved_fails("run_admin_action", call)
                    self.assertIn("This action needs its own page in I2G Admin", message)
                    self.assertNotIn("internal error", message)
        self.assertEqual(Sponsor.objects.count(), 2)


class CreatedRowsTests(AdminToolTestCase):
    """Both actions here run at once, without an approval: they are the two write-level actions (D-5)."""

    def test_a_copied_campaign_comes_back_with_its_id(self):
        campaign = EmailCampaign.objects.create(name="Spring update", subject="I2G", body="Hi", audience_type="manual")
        result = self.ok("run_admin_action", arguments("mail.EmailCampaign", "duplicate_campaigns_action", [campaign]))
        copy = EmailCampaign.objects.exclude(pk=campaign.pk).get()
        self.assertEqual(result["created"], [{"model": "mail.EmailCampaign", "pk": str(copy.pk), "repr": str(copy)}])
        self.assertNotIn("created_total", result)

    def test_only_readable_rows_are_listed_and_only_the_actions_own_model_with_text(self):
        def creates_rows(modeladmin, request, queryset):
            semester = Semester.objects.create(year=2031, season=1)
            Project.objects.create(semester=semester, project_title="Made by the action")
            modeladmin.log_addition(request, semester, [{"added": {}}])  # a history row: not readable over MCP
            return HttpResponseRedirect("/admin/")

        actions = {"publish_selected": (creates_rows, "publish_selected", "Pub")}
        with mock.patch.object(SemesterAdmin, "get_actions", return_value=actions):
            _, result = self.approved(
                "run_admin_action", arguments("projects.Semester", "publish_selected", [make_semester()])
            )
        semester = Semester.objects.get(year=2031)
        project = Project.objects.get(project_title="Made by the action")
        self.assertEqual(
            result["created"],
            [
                {"model": "projects.Semester", "pk": str(semester.pk), "repr": str(semester)},
                {"model": "projects.Project", "pk": str(project.pk)},
            ],
        )
        with (
            mock.patch.object(SemesterAdmin, "get_actions", return_value=actions),
            mock.patch.object(action_response, "MAX_CREATED", 1),
        ):
            semester.delete()
            _, result = self.approved(
                "run_admin_action", arguments("projects.Semester", "publish_selected", [make_semester(2026)])
            )
        self.assertEqual((len(result["created"]), result["created_total"]), (1, 2))
        self.assertTrue(LogEntry.objects.filter(object_repr=str(Semester.objects.get(year=2031))).exists())

    def test_an_action_that_creates_nothing_reports_nothing(self):
        _, result = self.approved(
            "run_admin_action", arguments("projects.Semester", "publish_selected", [make_semester()])
        )
        self.assertNotIn("created", result)

        def saves_rows(modeladmin, request, queryset):
            for semester in queryset:  # an edit saved row by row sends post_save too, but creates nothing
                semester.is_published = False
                semester.save()

        actions = {"publish_selected": (saves_rows, "publish_selected", "Pub")}
        with mock.patch.object(SemesterAdmin, "get_actions", return_value=actions):
            _, result = self.approved(
                "run_admin_action", arguments("projects.Semester", "publish_selected", list(Semester.objects.all()))
            )
        self.assertNotIn("created", result)
        self.assertFalse(Semester.objects.get().is_published)
