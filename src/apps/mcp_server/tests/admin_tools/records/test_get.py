from apps.authn.models import Member
from apps.mcp_server.tests.helpers import make_admin

from ..support import AdminToolTestCase, make_project, make_semester


class GetRecordTests(AdminToolTestCase):
    access_level = "read"

    def test_record_with_inline_children_and_link(self):
        semester = make_semester()
        project = make_project(semester, team_number="7")
        data = self.ok("get_record", {"model": "projects.semester", "pk": str(semester.pk)})
        self.assertEqual(data["repr"], "2025-2 Fall")
        self.assertEqual(data["record"]["year"], 2025)
        self.assertTrue(data["admin_url"].endswith(f"/admin/projects/semester/{semester.pk}/change/"))
        inline = data["inlines"][0]
        self.assertEqual((inline["model"], inline["count"], inline["truncated"]), ("projects.Project", 1, False))
        self.assertEqual(inline["rows"][0]["pk"], str(project.pk))
        self.assertEqual(inline["rows"][0]["semester_id"], str(semester.pk))
        self.assertEqual(data["many_to_many"], {})

    def test_member_hides_secrets_and_denied_relations(self):
        member = Member.objects.create_user(email="m@example.com", password="pw-Member-123!", is_active=True)
        data = self.ok("get_record", {"model": "authn.Member", "pk": str(member.pk)})
        for hidden in ("password", "is_staff", "is_superuser"):
            self.assertNotIn(hidden, data["record"])
        self.assertNotIn("groups", data["many_to_many"])
        self.assertNotIn("user_permissions", data["many_to_many"])

    def test_member_role_uses_effective_access(self):
        member = make_admin("role@example.com")
        target = {"model": "authn.Member", "pk": str(member.pk)}
        self.assertEqual(self.ok("get_record", target)["record"]["admin_role"], "admin")
        Member.objects.filter(pk=member.pk).update(is_active=False)
        self.assertEqual(self.ok("get_record", target)["record"]["admin_role"], "member")

    def test_missing_and_malformed_pks(self):
        self.assertIn("No semester with pk", self.fails("get_record", {"model": "projects.Semester", "pk": "nope"}))
        message = self.fails("get_record", {"model": "projects.Semester", "pk": "00000000-0000-0000-0000-000000000000"})
        self.assertIn("search_records", message)
        self.assertIn("'pk' is required", self.fails("get_record", {"model": "projects.Semester"}))
        self.assertIn("must be a string", self.fails("get_record", {"model": "projects.Semester", "pk": {"a": 1}}))
