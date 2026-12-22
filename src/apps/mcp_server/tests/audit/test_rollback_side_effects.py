"""What rolling back reaches beyond the call's rows: later rows a removal would delete, unlink or be blocked by, the
caches raw restores skip, and the registration Sheet a rollback does not re-sync."""

from datetime import date

from django.core.cache import cache

from apps.cms.models import CMSAsset, Sponsor
from apps.event.models import CurrentProjectSchedule, Event, EventRegistration, Ticket
from apps.event.services.current_projects import CURRENT_PROJECTS_CACHE_KEY
from apps.mail.models import EmailCampaign
from apps.mcp_server.services.audit.cascades import BLOCKS, DELETED_WITH, UNLINKED
from apps.mcp_server.services.audit.policies import REGISTRATION_NOTE
from apps.mcp_server.services.audit.rollback import rollback_call
from apps.mcp_server.tests.helpers import make_admin
from apps.projects.models import Project, Semester

from .base import RollbackCase


def make_event():
    day = date(2026, 5, 1)
    return Event.objects.create(name="Expo", date=day, end_date=day, location="UC Merced", description="Expo")


class RemovalReachesLaterRowsTest(RollbackCase):
    def conflicts(self):
        result = rollback_call(self.call, actor=self.admin)
        self.assertFalse(result["rolled_back"])
        return [(c["model"], c["reason"], c["fields"]) for c in result["conflicts"]]

    def test_a_child_added_after_a_create_is_a_conflict_not_a_silent_delete(self):
        semester = self.semester()
        self.record_create(semester)
        later = self.project(semester, "Added later")

        self.assertEqual(self.conflicts(), [("projects.project", DELETED_WITH, [])])
        self.assertTrue(Project.objects.filter(pk=later.pk).exists())
        self.assertTrue(Semester.objects.filter(pk=semester.pk).exists())

    def test_a_link_added_after_a_create_is_a_conflict(self):
        asset = CMSAsset.objects.create(name="Logo", file="cms/assets/logo.svg")
        self.record_create(asset)
        Sponsor.objects.create(name="Acme", logo=asset)

        self.assertEqual(self.conflicts(), [("cms.sponsor", UNLINKED, ["logo"])])

    def test_a_protecting_row_added_after_a_create_is_a_conflict(self):
        event = make_event()
        ticket = Ticket.objects.create(event=event, name="General")
        self.record_create(ticket)
        EventRegistration.objects.create(member=make_admin("guest@example.com"), event=event, ticket=ticket)

        self.assertEqual(self.conflicts(), [("event.eventregistration", BLOCKS, [])])

    def test_a_many_to_many_link_added_after_a_create_is_a_conflict(self):
        campaign = EmailCampaign.objects.create(subject="Hello")
        self.record_create(campaign)
        campaign.selected_members.set([make_admin("later@example.com")])

        self.assertEqual(
            self.conflicts(),
            [
                ("mail.emailcampaign", "changed since the call", ["selected_members"]),
                ("mail.emailcampaign_selected_members", DELETED_WITH, []),
            ],
        )

    def test_a_row_the_call_left_as_it_was_and_linked_since_is_a_conflict(self):
        """R2-F-04 skips rows a call left as they were, but not when removing a row it created would take one along."""
        old, new = self.semester(2023), self.semester(2025)
        kept = self.project(old, "Kept")
        self.record_create(new)

        def publish(obj):
            obj.is_published = True
            obj.save()

        self.record_update(old, publish, extra_rows=[kept])  # snapshots the project, leaves it as it was
        Project.objects.filter(pk=kept.pk).update(semester=new)  # linked to the created semester since

        self.assertEqual(self.conflicts(), [("projects.project", DELETED_WITH, [])])
        self.assertTrue(Project.objects.filter(pk=kept.pk, semester=new).exists())

    def test_rows_the_call_recorded_are_no_conflict(self):
        semester = self.semester()
        project = self.project(semester)
        self.record_create(semester, project)

        self.assertTrue(rollback_call(self.call, actor=self.admin)["rolled_back"])


class RollbackClearsSkippedCachesTest(RollbackCase):
    def setUp(self):
        super().setUp()
        cache.clear()

    def test_restoring_a_schedule_clears_the_current_projects_cache(self):
        schedule = CurrentProjectSchedule.objects.create(name="Spring", is_active=True)

        def rename(obj):
            obj.name = "Renamed"
            obj.save()

        self.record_update(schedule, rename)
        cache.set(CURRENT_PROJECTS_CACHE_KEY, ["stale"])

        with self.captureOnCommitCallbacks(execute=True):
            rollback_call(self.call, actor=self.admin)

        self.assertIsNone(cache.get(CURRENT_PROJECTS_CACHE_KEY))
        self.assertEqual(CurrentProjectSchedule.objects.get(pk=schedule.pk).name, "Spring")


class RegistrationChangesArePartialTest(RollbackCase):
    def test_deleting_a_registration_notes_the_sheet_is_not_re_synced(self):
        event = make_event()
        ticket = Ticket.objects.create(event=event, name="General")
        registration = EventRegistration.objects.create(
            member=make_admin("guest@example.com"), event=event, ticket=ticket
        )

        pk = registration.pk
        self.record_delete(registration)

        self.assertTrue(self.ctx.partial)
        self.assertEqual(self.ctx.side_effects, [REGISTRATION_NOTE])
        self.assertTrue(rollback_call(self.call, actor=self.admin)["rolled_back"])
        self.assertTrue(EventRegistration.objects.filter(pk=pk).exists())
