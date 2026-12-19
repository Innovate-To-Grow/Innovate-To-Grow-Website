from unittest import mock

from apps.projects.admin.semester import SemesterAdmin

from ..support import AdminToolTestCase


class DescribeModelTests(AdminToolTestCase):
    access_level = "read"

    def describe(self, model):
        return self.ok("describe_model", {"model": model})

    def test_semester_form_fields_choices_and_admin_settings(self):
        data = self.describe("PROJECTS.semester")
        self.assertEqual(data["model"], "projects.Semester")
        fields = {field["name"]: field for field in data["fields"]}
        self.assertEqual(set(fields), {"year", "season", "is_published"})
        self.assertTrue(fields["year"]["required"])
        self.assertEqual(fields["year"]["format"], "whole number")
        self.assertEqual(fields["season"]["choices"], [{"value": 1, "label": "Spring"}, {"value": 2, "label": "Fall"}])
        self.assertEqual(fields["is_published"]["format"], "true or false")
        self.assertFalse(fields["is_published"]["initial"])
        self.assertIn("label", data["readonly_fields"])
        self.assertIn("is_published", data["list_display"])
        self.assertNotIn("project_count", data["record_fields"])
        filters = {entry["field"]: entry for entry in data["list_filter"]}
        self.assertEqual(len(filters["season"]["choices"]), 2)
        self.assertEqual(data["ordering"], ["-year", "-season"])
        self.assertEqual(data["inlines"][0]["model"], "projects.Project")
        self.assertIn("update_record on projects.Project", data["inlines"][0]["note"])
        self.assertIn("team_number", data["inlines"][0]["fields"])
        actions = {action["name"]: action["description"] for action in data["actions"]}
        self.assertLessEqual({"publish_selected", "unpublish_selected"}, set(actions))
        self.assertNotIn("delete_selected", actions)
        self.assertEqual(actions["publish_selected"], "Publish selected semesters")

    def test_foreign_keys_point_at_search_records(self):
        data = self.describe("projects.Project")
        semester = next(field for field in data["fields"] if field["name"] == "semester")
        self.assertEqual(semester["related_model"], "projects.Semester")
        self.assertIn("search_records", semester["choices_note"])
        filters = {entry["field"]: entry for entry in data["list_filter"]}
        self.assertEqual(filters["semester_id"]["related_model"], "projects.Semester")
        self.assertIn("project_title", data["search_fields"])

    def test_datetime_json_and_help_text(self):
        news = {field["name"]: field for field in self.describe("cms.NewsArticle")["fields"]}
        self.assertIn("ISO 8601", news["published_at"]["format"])
        menu = {field["name"]: field for field in self.describe("cms.Menu")["fields"]}
        self.assertEqual(menu["items"]["format"], "any JSON value (object, list, ...)")
        self.assertIn("Machine-readable", menu["name"]["help_text"])

    def test_member_denied_fields_never_appear(self):
        data = self.describe("authn.Member")
        names = {field["name"] for field in data["fields"]} | set(data["record_fields"]) | set(data["list_display"])
        for hidden in ("password", "is_staff", "is_superuser", "groups", "user_permissions"):
            self.assertNotIn(hidden, names)
        self.assertNotIn("is_staff", {entry["field"] for entry in data["list_filter"]})
        self.assertTrue(data["inlines"])
        self.assertIn("I2G Admin", data["inlines"][0]["note"])

    def test_unknown_denied_and_malformed_models(self):
        self.assertIn("Unknown model", self.fails("describe_model", {"model": "projects.Nope"}))
        message = self.fails("describe_model", {"model": "cms.CMSPage"})
        self.assertIn("not available through the generic tools", message)
        self.assertIn("cms_* tools", message)
        self.assertIn("app_label.ModelName", self.fails("describe_model", {"model": "Semester"}))
        self.assertIn("app_label.ModelName", self.fails("describe_model", {}))

    def test_permission_comes_from_the_admin(self):
        with (
            mock.patch.object(SemesterAdmin, "has_view_permission", return_value=False),
            mock.patch.object(SemesterAdmin, "has_change_permission", return_value=False),
        ):
            message = self.fails("describe_model", {"model": "projects.Semester"})
        self.assertIn("does not allow you to view", message)
