"""A history over the estimated-input limit loses its oldest turns; the request is not refused with 413.

The estimate charges a token per non-ASCII UTF-8 byte, three per CJK character, so an ordinary Chinese conversation
within every character and turn limit is over the default limit after a few exchanges.
"""

from unittest.mock import patch

from apps.system_intelligence.services.public_assistant import estimate_public_input_tokens
from apps.system_intelligence.tests.public_assistant.chat.test_chat_api import (
    INVOKE_PATH,
    MOCK_RESULT,
    PublicAssistantChatTestBase,
)

CONTEXT_PATH = "apps.system_intelligence.views.chat_turn.build_public_context"
CONTEXT = "Innovate to Grow pairs student teams with industry partners. " * 80
LIMIT = 12_000


def _conversation(question, answer, exchanges=5):
    history = []
    for _ in range(exchanges):
        history += [{"role": "user", "content": question}, {"role": "assistant", "content": answer}]
    return history


class EstimatedInputFitTests(PublicAssistantChatTestBase):
    def setUp(self):
        super().setUp()
        self.config.public_assistant_max_estimated_input_tokens = LIMIT
        self.config.public_assistant_max_history_chars = 8000
        self.config.public_assistant_max_history_messages = 10
        self.config.save()

    def ask(self, message, history):
        with patch(CONTEXT_PATH, return_value=CONTEXT), patch(INVOKE_PATH, return_value=MOCK_RESULT) as invoke:
            response = self.client.post(self.chat_url, {"message": message, "history": history}, format="json")
        return response, invoke

    def test_a_cjk_conversation_drops_its_oldest_turns_and_is_answered(self):
        question = "这个项目的团队有多少名学生？他们来自哪些专业？请简单介绍。"
        answer = "该项目由五名学生组成，分别来自计算机科学、机械工程和管理专业。" * 26
        history = _conversation(question, answer)
        self.assertLessEqual(sum(len(turn["content"]) for turn in history), 8000)
        self.assertGreater(
            estimate_public_input_tokens(message=question, history=history, config=self.config, context=CONTEXT), LIMIT
        )

        response, invoke = self.ask(question, history)

        self.assertEqual(response.status_code, 200)
        sent = invoke.call_args.kwargs["history"]
        self.assertGreaterEqual(len(sent), 2)
        self.assertLess(len(sent), len(history))
        self.assertEqual(sent, history[-len(sent) :])  # the newest turns, unchanged
        self.assertLessEqual(
            estimate_public_input_tokens(message=question, history=sent, config=self.config, context=CONTEXT), LIMIT
        )

    def test_a_history_that_fits_is_sent_whole(self):
        history = _conversation("How many students are on this team?", ("The team has five students. " * 28).strip())

        response, invoke = self.ask("How many students are on this team?", history)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(invoke.call_args.kwargs["history"], history)

    def test_a_message_that_does_not_fit_without_any_history_is_still_refused(self):
        self.config.public_assistant_max_estimated_input_tokens = 100
        self.config.save()

        response, invoke = self.ask("Tell me about the projects.", _conversation("Hi", "Hello!", exchanges=1))

        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.data["code"], "input_too_large")
        invoke.assert_not_called()
