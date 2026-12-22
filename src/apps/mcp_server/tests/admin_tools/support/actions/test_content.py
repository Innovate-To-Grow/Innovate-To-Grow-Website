from unittest.mock import patch

from apps.cms.models import CMSBlock, CMSPage, CustomCssRevision, RouteRedirect, SiteSettings
from apps.mail.models import EmailCampaign
from apps.mcp_server.tests.helpers import decide
from apps.projects.models import Semester

from .. import make_project, make_semester
from .browser import ActionCase, selection


class ContentActions(ActionCase):
    def test_css_restore_rechecks_current_public_values(self):
        settings = SiteSettings.load()
        css = "main { color: red; }"
        revision = CustomCssRevision.objects.create(site_settings=settings, css=css)
        call = selection("restore_revision", revision)
        decide(self.ok(*call), self.admin)
        SiteSettings.objects.filter(pk=settings.pk).update(custom_css="body { color: black; }")
        self.assertIn("changed", self.fails(*call))

        def read():
            return SiteSettings.load().custom_css, CustomCssRevision.objects.filter(created_by=self.admin).count()

        self.compare("restore_revision", read, revision)
        self.assertEqual(read(), (css, 1))

    @patch("apps.cms.services.amplify.jobs.schedule_amplify_redirect_sync", return_value=None)
    def test_mixed_redirect_selection_keeps_valid_edits_and_reports_both_outcomes(self, schedule):
        valid = RouteRedirect.objects.create(source_path="/before", destination_path="/schedule")
        invalid = RouteRedirect.objects.create(source_path="/also-before", destination_path="/schedule")
        RouteRedirect.objects.filter(pk=invalid.pk).update(destination_path="/no-longer-a-page")

        def read():
            return set(RouteRedirect.objects.filter(is_active=True).values_list("pk", flat=True))

        _, result = self.compare("activate_redirects", read, valid, invalid)
        self.assertEqual(read(), {valid.pk})
        self.assertTrue(result["partial_success"])
        self.assertEqual({note["level"] for note in result["messages"]}, {"success", "error"})
        self.compare("retry_edge_sync", lambda: RouteRedirect.objects.get(pk=valid.pk).edge_sync_status, valid)
        self.assertEqual(schedule.call_count, 2)
        self.assertEqual(schedule.call_args.kwargs, {"immediate": True, "redirect_ids": [valid.pk]})
        self.compare("deactivate_redirects", read, valid)
        self.assertFalse(read())

    def test_page_copy_rechecks_its_blocks_and_preserves_data(self):
        page = CMSPage.objects.create(title="Front", slug="front", route="/front")
        action = "duplicate_pages"
        call = selection(action, page)
        decide(self.ok(*call), self.admin)
        block = CMSBlock.objects.create(page=page, block_type="rich_text", data={"html": "<p>Hello</p>"})
        self.assertIn("changed", self.fails(*call))

        baseline = list(CMSPage.objects.values_list("pk", flat=True))

        def read():
            copy = CMSPage.objects.exclude(pk__in=baseline).get()
            return copy.status, copy.route, copy.blocks.get().data

        _, response = self.compare(action, read, page)
        self.assertEqual(read()[0], "draft")
        self.assertEqual(read()[2], block.data)
        self.assertEqual(len(response["created"]), 1)

    def test_mail_copy_carries_its_audience(self):
        campaign = EmailCampaign.objects.create(subject="Updates", body="Review", audience_type="selected_members")
        campaign.selected_members.add(self.admin)

        def read():
            obj = EmailCampaign.objects.exclude(pk=campaign.pk).get()
            return obj.status, obj.subject, obj.body, obj.selected_members.get()

        self.compare("duplicate_campaigns_action", read, campaign)
        self.assertEqual(read(), ("draft", campaign.subject, campaign.body, self.admin))

    def test_publish_rechecks_children_and_unpublish(self):
        semester = make_semester(is_published=False)
        call = selection("publish_selected", semester)
        decide(self.ok(*call), self.admin)
        make_project(semester)
        self.assertIn("changed", self.fails(*call))

        def read():
            return Semester.objects.get(pk=semester.pk).is_published

        self.compare("publish_selected", read, semester)
        self.assertTrue(read())
        self.compare("unpublish_selected", read, semester)
        self.assertFalse(read())
