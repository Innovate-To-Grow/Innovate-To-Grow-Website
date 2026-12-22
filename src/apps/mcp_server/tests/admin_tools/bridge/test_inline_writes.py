"""D-1: create_record / update_record write an event's ticket types and questions through the Event admin's own
inline formsets, in the same save, history and rollback as the event."""

from datetime import date

from django.contrib.admin.models import LogEntry

from apps.event.models import Event, EventRegistration, Question, Ticket
from apps.mcp_server.models import McpApproval, McpCallLog, McpChange
from apps.mcp_server.services.audit.rollback import rollback_call
from apps.mcp_server.tests.helpers import make_admin

from ..support import AdminToolTestCase

EVENT_VALUES = {
    "name": "Spring Expo",
    "slug": "spring-expo",
    "date": "2026-05-01",
    "end_date": "2026-05-01",
    "location": "UC Merced",
    "description": "Expo day",
}


def make_event() -> Event:
    return Event.objects.create(
        name="Expo", slug="expo", date=date(2026, 5, 1), location="UC Merced", description="Expo day"
    )


def messages_of(result) -> str:
    return " ".join(entry["message"] for entry in result["messages"])


class InlineWriteTests(AdminToolTestCase):
    access_level = "write"

    def setUp(self):
        super().setUp()
        self.event = make_event()
        self.general = Ticket.objects.create(event=self.event, name="General", order=1)
        self.student = Ticket.objects.create(event=self.event, name="Student", order=2)

    def update(self, inlines, **extra) -> dict:
        return {"model": "event.Event", "pk": str(self.event.pk), "inlines": inlines, **extra}

    def test_create_adds_ticket_types_and_questions_in_the_same_save(self):
        inlines = {
            "event.Ticket": [{"values": {"name": "General", "order": 1}}],
            "event.question": [{"values": {"text": "Dietary needs?", "is_required": True}}],
        }

        result = self.ok("create_record", {"model": "event.Event", "values": EVENT_VALUES, "inlines": inlines})

        event = Event.objects.get(pk=result["pk"])
        ticket = event.tickets.get()
        self.assertEqual((ticket.name, ticket.order), ("General", 1))
        self.assertEqual((event.questions.get().text, event.questions.get().is_required), ("Dietary needs?", True))
        self.assertIn(f"event.Ticket rows: added Spring Expo - General (pk {ticket.pk}).", messages_of(result))
        history = LogEntry.objects.get(object_id=str(event.pk)).get_change_message()
        self.assertIn("General", history)
        change = McpChange.objects.get(call__tool="create_record")
        self.assertEqual(
            {record["model"] for record in change.after}, {"event.event", "event.ticket", "event.question"}
        )

    def test_update_changes_named_rows_adds_new_ones_and_leaves_the_rest_alone(self):
        untouched = Ticket.objects.get(pk=self.student.pk).updated_at
        inlines = {
            "event.Ticket": [
                {"pk": str(self.general.pk), "values": {"name": "General admission"}},
                {"values": {"name": "VIP", "order": 3}},
            ]
        }

        result = self.ok("update_record", self.update(inlines))

        names = sorted(self.event.tickets.values_list("name", flat=True))
        self.assertEqual(names, ["General admission", "Student", "VIP"])
        self.assertEqual(Ticket.objects.get(pk=self.student.pk).updated_at, untouched)
        vip = Ticket.objects.get(name="VIP")
        self.assertIn(f"added Expo - VIP (pk {vip.pk}); changed Expo - General admission", messages_of(result))
        self.assertEqual(McpCallLog.objects.get(tool="update_record").access, "write")

    def test_the_parent_and_its_rows_change_together(self):
        inlines = {"event.Ticket": [{"pk": str(self.general.pk), "values": {"order": 5}}]}

        self.ok("update_record", self.update(inlines, values={"location": "Main hall"}))

        self.event.refresh_from_db()
        self.general.refresh_from_db()
        self.assertEqual((self.event.location, self.general.order), ("Main hall", 5))

    def test_invalid_rows_save_nothing_and_name_the_row(self):
        inlines = {"event.Ticket": [{"pk": str(self.general.pk), "values": {"order": -1}}, {"values": {"name": ""}}]}

        refusal = self.fails("update_record", self.update(inlines, values={"location": "Main hall"}))

        self.assertIn("I2G Admin refused the inline rows", refusal)
        self.assertIn(f'"row": "pk {self.general.pk}"', refusal)
        self.assertIn('"row": "new row 1"', refusal)
        self.event.refresh_from_db()
        self.assertEqual((self.event.location, self.event.tickets.count()), ("UC Merced", 2))

    def test_deleting_a_row_is_refused_below_full_access(self):
        delete = {"event.Ticket": [{"pk": str(self.student.pk), "delete": True}]}

        refusal = self.fails("update_record", self.update(delete))

        self.assertIn("Nothing was changed. This change is destructive (Deletes the ticket Expo - Student", refusal)
        self.assertTrue(Ticket.objects.filter(pk=self.student.pk).exists())

    def test_deleting_a_ticket_in_use_is_refused_by_the_admin(self):
        guest = make_admin("guest@example.com")
        EventRegistration.objects.create(member=guest, event=self.event, ticket=self.student)
        self.grant("full")
        delete = {"event.Ticket": [{"pk": str(self.student.pk), "delete": True}]}

        refusal = self.fails("update_record", self.update(delete))

        self.assertIn("protected related objects", refusal)
        self.assertFalse(McpApproval.objects.exists())


class InlineApprovalTests(AdminToolTestCase):
    def setUp(self):
        super().setUp()
        self.event = make_event()
        self.ticket = Ticket.objects.create(event=self.event, name="Student", order=2)
        self.question = Question.objects.create(event=self.event, text="Dietary needs?")

    def test_one_approval_covers_the_parent_and_the_rows(self):
        arguments = {
            "model": "event.Event",
            "pk": str(self.event.pk),
            "values": {"registration_open": False},
            "inlines": {
                "event.Ticket": [{"pk": str(self.ticket.pk), "delete": True}],
                "event.Question": [{"pk": str(self.question.pk), "values": {"is_required": True}}],
            },
        }
        Event.objects.filter(pk=self.event.pk).update(registration_open=True)

        preview, result = self.approved("update_record", arguments)

        self.assertEqual([hit["field"] for hit in preview["changes"]], ["registration_open"])
        deleted = {"reason": "Deletes the ticket Expo - Student", "model": "event.Ticket", "pk": str(self.ticket.pk)}
        self.assertEqual(preview["inline_changes"], [deleted])
        self.assertIn("deleted Expo - Student", messages_of(result))
        self.assertFalse(Ticket.objects.filter(pk=self.ticket.pk).exists())
        self.question.refresh_from_db()
        self.assertTrue(self.question.is_required)
        self.assertEqual(McpApproval.objects.count(), 1)

    def test_a_rollback_puts_the_rows_back(self):
        arguments = {
            "model": "event.Event",
            "pk": str(self.event.pk),
            "inlines": {
                "event.Ticket": [{"pk": str(self.ticket.pk), "delete": True}, {"values": {"name": "VIP"}}],
                "event.Question": [{"pk": str(self.question.pk), "values": {"text": "Allergies?"}}],
            },
        }
        self.approved("update_record", arguments)
        call = McpCallLog.objects.filter(tool="update_record").latest("created_at")

        result = rollback_call(call, actor=self.admin)

        self.assertTrue(result["rolled_back"])
        self.assertEqual(list(self.event.tickets.values_list("name", flat=True)), ["Student"])
        self.question.refresh_from_db()
        self.assertEqual(self.question.text, "Dietary needs?")
