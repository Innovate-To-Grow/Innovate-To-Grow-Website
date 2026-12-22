"""Earlier assistant replies in the history must not lock the conversation with a 400 on every later turn.

The widget sends the last turns back verbatim. A reply is bounded by the response token limit, not by the visitor's
message cap, so it can be longer than that cap; an empty reply comes back as an empty turn.
"""

from unittest.mock import patch

from apps.system_intelligence.tests.public_assistant.chat.test_chat_api import (
    INVOKE_PATH,
    MOCK_RESULT,
    PublicAssistantChatTestBase,
)

QUESTION = {"role": "user", "content": "What projects are students working on this semester?"}


class AssistantTurnsInTheHistoryTests(PublicAssistantChatTestBase):
    def setUp(self):
        super().setUp()
        self.config.public_assistant_max_message_chars = 2000
        self.config.public_assistant_max_history_chars = 8000
        self.config.save()

    def ask(self, history):
        with patch(INVOKE_PATH, return_value=MOCK_RESULT) as invoke:
            response = self.client.post(self.chat_url, {"message": "Tell me more", "history": history}, format="json")
        return response, invoke

    def test_a_reply_longer_than_the_message_cap_is_sent_to_the_model(self):
        reply = {"role": "assistant", "content": "This semester's projects:" + "\n- A project" * 230}
        self.assertGreater(len(reply["content"]), 2000)

        response, invoke = self.ask([QUESTION, reply])

        self.assertEqual(response.status_code, 200)
        self.assertEqual(invoke.call_args.kwargs["history"], [QUESTION, reply])

    def test_an_empty_reply_is_dropped(self):
        follow_up = {"role": "user", "content": "Hello?"}
        history = [QUESTION, {"role": "assistant", "content": ""}, follow_up, {"role": "assistant", "content": "  "}]

        response, invoke = self.ask(history)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(invoke.call_args.kwargs["history"], [QUESTION, follow_up])

    def test_long_replies_over_the_history_budget_drop_the_oldest_turns(self):
        self.config.public_assistant_max_history_chars = 3000
        self.config.save()
        newest = [{"role": "user", "content": "And the next one?"}, {"role": "assistant", "content": "y" * 2800}]
        history = [QUESTION, {"role": "assistant", "content": "x" * 2500}, *newest]

        response, invoke = self.ask(history)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(invoke.call_args.kwargs["history"], newest)
