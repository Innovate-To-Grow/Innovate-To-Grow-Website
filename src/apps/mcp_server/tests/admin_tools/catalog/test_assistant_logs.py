"""Assistant logs use explicit Admin operations rather than the generic record tools."""

from django.utils import timezone

from apps.authn.models import Member
from apps.system_intelligence.models import AssistantConversationLog, AssistantMessageLog

from ..support import AdminToolTestCase

PROMPT = "Which projects won last fall?"
REFUSED = "is not available through the generic tools"


class AssistantLogTests(AdminToolTestCase):
    def setUp(self):
        super().setUp()
        Member.objects.filter(pk=self.admin.pk).update(is_superuser=True)
        self.conversation = AssistantConversationLog.objects.create(
            source=AssistantConversationLog.SOURCE_PUBLIC_CHAT, user=self.admin, last_activity_at=timezone.now()
        )
        self.message = AssistantMessageLog.objects.create(
            conversation=self.conversation,
            prompt=PROMPT,
            reply="Smart irrigation.",
            status=AssistantMessageLog.STATUS_OK,
        )
        self.logs = {
            "system_intelligence.AssistantConversationLog": self.conversation.pk,
            "system_intelligence.AssistantMessageLog": self.message.pk,
        }

    def test_the_logs_are_never_listed(self):
        listed = {entry["model"] for entry in self.ok("list_models", {"query": "assistant"})["models"]}

        self.assertFalse(listed & set(self.logs))

    def test_every_generic_tool_refuses_them(self):
        for label, pk in self.logs.items():
            calls = {
                "describe_model": {"model": label},
                "search_records": {"model": label, "query": "irrigation"},
                "get_record": {"model": label, "pk": str(pk)},
                "update_record": {"model": label, "pk": str(pk), "values": {"prompt": "edited"}},
                "delete_record": {"model": label, "pk": str(pk)},
                "run_admin_action": {"model": label, "action": "delete_selected", "pks": [str(pk)]},
            }
            for tool, arguments in calls.items():
                with self.subTest(label=label, tool=tool):
                    message = self.fails(tool, arguments)
                    self.assertIn(REFUSED, message)
                    self.assertNotIn(PROMPT, message)
        self.assertEqual(AssistantMessageLog.objects.get().prompt, PROMPT)

    def test_reviewed_operations_read_log_content_and_history(self):
        conversation_label, message_label = self.logs
        detail = self.ok(
            "preview_admin_operation",
            {
                "operation": message_label + ".records",
                "parameters": {"filters": {"conversation_id": str(self.conversation.pk)}, "query": "irrigation"},
            },
        )
        self.assertEqual(detail["records"][0]["prompt"], PROMPT)
        listing = self.ok("list_admin_capabilities", {"model": message_label, "pk": str(self.message.pk)})
        self.assertEqual(listing["record_tools"]["view"]["operation"], message_label + ".records")
        for label in (conversation_label, message_label):
            history = self.ok("get_record_history", {"model": label, "pk": str(self.logs[label])})
            self.assertEqual(history["entries"], [])

    def test_a_members_record_does_not_lead_to_their_chats(self):
        record = self.ok("get_record", {"model": "authn.Member", "pk": str(self.admin.pk)})

        self.assertNotIn(PROMPT, str(record))
        self.assertNotIn("AssistantConversationLog", str(record))
