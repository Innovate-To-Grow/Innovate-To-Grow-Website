from unittest import mock

from apps.projects.admin.semester import SemesterAdmin

from ..support import AdminToolTestCase


class ListModelsTests(AdminToolTestCase):
    access_level = "read"

    def labels(self, **arguments):
        return {entry["model"] for entry in self.ok("list_models", arguments)["models"]}

    def test_lists_registered_readable_models_with_permissions(self):
        data = self.ok("list_models", {})
        self.assertEqual(data["count"], len(data["models"]))
        semester = next(entry for entry in data["models"] if entry["model"] == "projects.Semester")
        self.assertEqual(semester["app"], "Projects")
        self.assertEqual(
            semester["permissions"], {"view": True, "add": True, "change": True, "delete": True, "can_write": True}
        )

    def test_denied_models_are_never_listed(self):
        labels = self.labels()
        for hidden in (
            "admin.LogEntry",
            "cms.CMSPage",
            "mail.LoginLinkToken",
            "core.AWSCredentialConfig",
            "token_blacklist.OutstandingToken",
        ):
            self.assertNotIn(hidden, labels)
        self.assertFalse(any(label.startswith("mcp_server.") for label in labels))

    def test_write_denied_models_are_listed_read_only(self):
        entry = next(
            e for e in self.ok("list_models", {"app": "authn"})["models"] if e["model"] == "authn.ContactEmail"
        )
        self.assertFalse(entry["permissions"]["can_write"])

    def test_filters_by_app_and_query(self):
        self.assertEqual(
            self.labels(app="Projects") - {"projects.Semester", "projects.Project"},
            self.labels(app="projects") - {"projects.Semester", "projects.Project"},
        )
        self.assertTrue(all(label.startswith("projects.") for label in self.labels(app="projects")))
        self.assertEqual(self.labels(query="semester"), {"projects.Semester"})
        self.assertEqual(self.labels(app="projects", query="no-such-thing"), set())

    def test_models_the_admin_hides_are_skipped(self):
        with (
            mock.patch.object(SemesterAdmin, "has_view_permission", return_value=False),
            mock.patch.object(SemesterAdmin, "has_change_permission", return_value=False),
        ):
            self.assertNotIn("projects.Semester", self.labels(app="projects"))

    def test_bad_argument_type_is_a_tool_error(self):
        self.assertIn("must be a string", self.fails("list_models", {"app": ["projects"]}))
