"""The cascade impact counts the rows Django deletes without loading them (``Collector.fast_deletes``).

Django removes a CASCADE child that has no delete signals and no relations of its own, and every many-to-many link,
with one query instead of loading the rows. The impact counted only the loaded rows, so such a delete was reported as
having no cascade, and the assistant's delete proposal hid from its approver the rows the delete would also remove.
"""

from unittest.mock import patch

from django.contrib.auth.models import Group
from django.core.cache import cache
from django.test import TestCase, tag

from apps.authn.models import Member
from apps.core.services.db_tools.safe_orm import collect_cascade_impact
from apps.event.models.schedule.models import EventScheduleSection, EventScheduleSlot, EventScheduleTrack
from apps.system_intelligence.models import ChatConversation, SystemIntelligenceActionRequest
from apps.system_intelligence.services import actions


@tag("safe_orm")
class FastDeletedRowsTests(TestCase):
    def setUp(self):
        cache.clear()
        section = EventScheduleSection.objects.create(config=None, code="A", label="Section A")
        self.track = EventScheduleTrack.objects.create(section=section, track_number=1, display_order=1)
        for order in (1, 2, 3):
            EventScheduleSlot.objects.create(track=self.track, slot_order=order, team_name=f"Team {order}")

    def test_children_deleted_with_one_query_are_counted(self):
        self.assertEqual(
            collect_cascade_impact(self.track),
            {"total": 3, "related": [{"model": "event.EventScheduleSlot", "count": 3}]},
        )

    def test_many_to_many_links_are_counted(self):
        group = Group.objects.create(name="Reviewers")
        for number in (1, 2):
            member = Member.objects.create_user(email=f"reviewer{number}@example.com", password="x", is_active=True)
            member.groups.add(group)

        self.assertEqual(
            collect_cascade_impact(group),
            {"total": 2, "related": [{"model": "authn.Member_groups", "count": 2}]},
        )

    def test_a_row_reached_by_two_relations_counts_once(self):
        overlapping = [
            EventScheduleSlot.objects.filter(track=self.track),
            EventScheduleSlot.objects.filter(slot_order=1),
        ]

        def collect(collector, objs, *args, **kwargs):
            collector.fast_deletes = overlapping

        with patch(
            "apps.core.services.db_tools.safe_orm.cascade.Collector.collect", autospec=True, side_effect=collect
        ):
            impact = collect_cascade_impact(self.track)

        self.assertEqual(impact["total"], 3)

    def test_a_delete_proposal_names_the_children_and_keeps_them_until_approval(self):
        admin = Member.objects.create_user(email="admin@example.com", password="x", is_active=True, is_staff=True)
        conversation = ChatConversation.objects.create(created_by=admin)
        context = actions.set_action_context(str(conversation.pk), str(admin.pk))
        try:
            actions.propose_db_delete("event", "EventScheduleTrack", str(self.track.pk))
        finally:
            actions.reset_action_context(context)

        proposal = SystemIntelligenceActionRequest.objects.get(conversation=conversation)
        self.assertEqual(proposal.status, SystemIntelligenceActionRequest.STATUS_PENDING)
        self.assertEqual(
            proposal.payload["cascade"], {"total": 3, "related": [{"model": "event.EventScheduleSlot", "count": 3}]}
        )
        self.assertIn("3 event.EventScheduleSlot", proposal.summary)
        self.assertTrue(EventScheduleTrack.objects.filter(pk=self.track.pk).exists())
        self.assertEqual(EventScheduleSlot.objects.filter(track=self.track).count(), 3)
