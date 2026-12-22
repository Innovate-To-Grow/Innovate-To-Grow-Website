"""create_record / update_record repeat the note that applies to the row they wrote: a sync overwrites it (F-08), or a
new member has no email to sign in or get mail with (F-14)."""

from apps.authn.models import ContactEmail, ContactPhone, Member
from apps.event.models import CurrentProject, CurrentProjectSchedule
from apps.mcp_server.services.tools.admin.catalog.notes import MEMBER_NOTE, write_note

from ..support import AdminToolTestCase, make_project, make_semester


class WriteNoteTests(AdminToolTestCase):
    access_level = "write"

    def test_a_new_member_without_contacts_is_told_it_has_no_email(self):
        data = self.ok("create_record", {"model": "authn.Member", "values": {"first_name": "Ada", "last_name": "Test"}})
        self.assertIn("no email address or phone number", data["note"])
        self.assertIn("Members > Import Excel", data["note"])
        self.assertFalse(ContactEmail.objects.filter(member_id=data["pk"]).exists())
        # Only a new member gets it: an edit of the same member is not about creating one.
        update = self.ok("update_record", {"model": "authn.Member", "pk": data["pk"], "values": {"title": "Dr"}})
        self.assertNotIn("note", update)

    def test_a_new_member_with_a_contact_gets_no_note(self):
        """A member with an inline contact does not need the sign-in warning."""
        member = Member.objects.create_user(first_name="Ada", is_active=True)
        self.assertEqual(write_note(member, created=True), MEMBER_NOTE)
        ContactEmail.objects.create(member=member, email_address="ada@example.com", email_type="primary")
        self.assertIsNone(write_note(member, created=True))
        ContactEmail.objects.filter(member=member).delete()
        ContactPhone.objects.create(member=member, phone_number="2025550123", region="1-US")
        self.assertIsNone(write_note(member, created=True))

    def test_sheet_synced_projects_say_the_sync_overwrites_them(self):
        semester = make_semester()
        synced = make_project(semester, "From the sheet", source="sheet")
        manual = make_project(semester, "Typed in")
        values = {"organization": "Example Org"}
        data = self.ok("update_record", {"model": "projects.Project", "pk": str(synced.pk), "values": values})
        self.assertIn("sync_past_projects", data["note"])
        self.assertIn("overwrites them or deletes them", data["note"])
        data = self.ok("update_record", {"model": "projects.Project", "pk": str(manual.pk), "values": values})
        self.assertNotIn("note", data)

    def test_schedule_projects_say_the_schedule_sync_rewrites_them(self):
        schedule = CurrentProjectSchedule.objects.create(name="2026 Spring", is_active=True)
        project = CurrentProject.objects.create(schedule=schedule, team_number="101", project_title="Solar Kiln")
        self.grant("full")
        _, data = self.approved(
            "update_record",
            {"model": "event.CurrentProject", "pk": str(project.pk), "values": {"organization": "Example Org"}},
        )
        self.assertIn("lasts only until the next sync", data["note"])
