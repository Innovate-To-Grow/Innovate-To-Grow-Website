"""What describe_model says beyond the admin's settings: unavailable actions and why (F-16, F-18), the buttons and pages
only I2G Admin has (F-12), notes on synced and contact-less rows (F-08, F-14), and computed record fields (F-05, F-10)."""

from unittest import mock

from apps.authn.admin.members.contact.email import ContactEmailAdmin

from ..support import AdminToolTestCase


def do_nothing(modeladmin, request, queryset):
    return None


class DescribeExtrasTests(AdminToolTestCase):
    access_level = "read"

    def describe(self, model):
        return self.ok("describe_model", {"model": model})

    def unavailable(self, data) -> dict:
        return {entry["name"]: entry for entry in data["unavailable_actions"]}

    def test_file_and_own_page_actions_are_listed_as_unavailable_with_the_reason(self):
        semester = self.describe("projects.Semester")
        self.assertNotIn("export_data", {action["name"] for action in semester["actions"]})
        export = self.unavailable(semester)["export_data"]
        self.assertEqual(export["description"], "Export selected data")
        self.assertIn("read rows with search_records", export["reason"])
        sponsor = self.describe("cms.Sponsor")
        self.assertEqual(sponsor["actions"], [])
        self.assertIn("choose the record to keep", self.unavailable(sponsor)["merge_selected"]["reason"])
        member = self.unavailable(self.describe("authn.Member"))
        for name in ("export_members_to_excel", "export_members_to_vcard"):
            self.assertIn("only downloads a file", member[name]["reason"])
        self.assertNotIn("delete_selected", member)

    def test_a_read_only_model_offers_no_action(self):
        actions = {"tidy": (do_nothing, "tidy", "Tidy selected %(verbose_name_plural)s")}
        with mock.patch.object(ContactEmailAdmin, "get_actions", return_value=actions):
            data = self.describe("authn.ContactEmail")
        self.assertEqual(data["actions"], [])
        tidy = self.unavailable(data)["tidy"]
        self.assertEqual(tidy["description"], "Tidy selected Contact Emails")
        self.assertIn("read-only over MCP", tidy["reason"])
        # Its real actions: none offered, and a withheld one keeps its own reason.
        real = self.describe("authn.ContactEmail")
        self.assertEqual(real["actions"], [])
        self.assertIn("read rows with search_records", self.unavailable(real)["export_data"]["reason"])

    def test_admin_only_buttons_and_pages(self):
        member = self.describe("authn.Member")["admin_only"]
        self.assertIn("only in I2G Admin", member["note"])
        features = {feature["name"]: feature for feature in member["features"]}
        self.assertIn("Import Excel", features)
        self.assertIn("members.stage", features["Import Excel"]["over_mcp"])
        self.assertNotIn("over_mcp", features["Login as Member"])
        self.assertIn("find_members", features["Export Excel"]["over_mcp"])
        semester = {
            feature["name"]: feature for feature in self.describe("projects.Semester")["admin_only"]["features"]
        }
        self.assertEqual(semester["Publish All"]["over_mcp"], "projects.publish_all")
        campaign = {f["name"]: f for f in self.describe("mail.EmailCampaign")["admin_only"]["features"]}
        self.assertIn("send_email_campaign", campaign["Send Campaign"]["over_mcp"])
        self.assertNotIn("admin_only", self.describe("cms.Menu"))

    def test_notes_on_synced_rows_and_new_members(self):
        self.assertIn("sync_project_schedule", self.describe("event.CurrentProject")["notes"][0])
        self.assertIn("source is 'sheet'", self.describe("projects.Project")["notes"][0])
        self.assertIn("no email address or phone number", self.describe("authn.Member")["notes"][0])
        self.assertNotIn("notes", self.describe("projects.Semester"))

    def test_computed_and_not_secret_record_fields(self):
        asset = self.describe("cms.CMSAsset")
        self.assertEqual(
            asset["computed_record_fields"], ["public_url", "extension", "is_image", "size (get_record only)"]
        )
        self.assertNotIn("file", asset["record_fields"])
        self.assertNotIn("computed_record_fields", self.describe("cms.Sponsor"))
        self.assertIn("design_tokens", self.describe("cms.SiteSettings")["record_fields"])
