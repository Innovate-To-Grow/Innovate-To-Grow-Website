"""Read the same values as the custom fields on the edit page."""

from django.apps import apps

from apps.cms.models import CustomCssRevision, SiteSettings
from apps.event.models import CurrentProjectSchedule
from apps.mail.models import EmailCampaign, SmsCampaign
from apps.mail.services.campaign.content.preview import HTML_MARKER
from apps.mcp_server.services.operations.protected.records import COLUMNS, projection_columns
from apps.projects.models import PastProjectShare

from ..workflows import DESCRIBE, WorkflowTests


class DisplayTests(WorkflowTests):
    access_level = "read"

    def test_all_protected_list_projections_match_their_descriptions(self):
        for label in sorted(COLUMNS):
            with self.subTest(model=label):
                operation = label + ".records"
                metadata = self.ok(DESCRIBE, {"operation": operation})
                result = self.inspect(operation)
                names = projection_columns(apps.get_model(label))
                self.assertEqual(metadata["columns"], names)
                self.assertEqual(result["columns"], names)
                for row in result["records"]:
                    self.assertEqual(set(row), {"pk", *names})

    def detail(self, obj):
        return self.ok("get_record", {"model": obj._meta.label, "pk": str(obj.pk)})

    def test_renderers_show_css_project_selection_and_winner_settings(self):
        settings = SiteSettings.load()
        self.assertTrue(any(key.startswith("token__") for key in self.detail(settings)["form_values"]))
        revision = CustomCssRevision.objects.create(site_settings=settings, css="body {color: teal}")
        self.assertEqual(self.detail(revision)["record"]["css"], revision.css)
        share = PastProjectShare.objects.create(created_by=self.admin, name="Temporary", rows=[{"team": "Robotics"}])
        self.assertEqual(self.detail(share)["record"]["rows"], share.rows)
        schedule = CurrentProjectSchedule.objects.create(is_active=False)
        actual = self.detail(schedule)["record"]
        for name in ("show_winners", "winners_display", "grand_winners"):
            self.assertEqual(actual[name], getattr(schedule, name))

    def test_campaign_editor_uses_the_form_initials_without_the_storage_marker(self):
        html = "<b>Welcome</b>"
        campaign = EmailCampaign.objects.create(subject="Welcome", body=HTML_MARKER + html)
        data = self.detail(campaign)
        self.assertEqual(data["form_values"]["body"], html)
        self.assertEqual(data["form_values"]["body_format"], "html")
        self.assertIn("exclude_ticket_id", data["record"])
        sms = SmsCampaign.objects.create(message="Welcome")
        self.assertEqual(set(self.detail(sms)["form_values"]), {"ticket", "exclude_ticket"})
