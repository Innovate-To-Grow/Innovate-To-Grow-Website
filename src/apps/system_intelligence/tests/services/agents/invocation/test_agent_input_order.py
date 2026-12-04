"""The staff agent's input starts with a user turn and alternates, and still carries the pending-action and summary notes.

Bedrock's Converse API refuses a conversation that starts with an assistant turn. The notes used to lead the input as
assistant turns, so a follow-up sent while an action awaited approval, and every turn of a compacted chat, failed.
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase

from apps.core.models import AWSCredentialConfig
from apps.event.tests.helpers import make_superuser
from apps.system_intelligence.models import (
    ChatConversation,
    ChatMessage,
    SystemIntelligenceActionRequest,
    SystemIntelligenceConfig,
)
from apps.system_intelligence.services.agents.context_manager import prepare_conversation_context
from apps.system_intelligence.services.agents.invocation.history import split_history_and_current_message
from apps.system_intelligence.services.agents.invocation.runner import normalize_input_messages, run_agent_invocation

RUNNER = "apps.system_intelligence.services.agents.invocation.runner"
CONTEXT_MANAGER = "apps.system_intelligence.services.agents.context_manager"


def _assert_user_first_and_alternating(test, items):
    roles = [item["role"] for item in items]
    test.assertEqual(roles[0], "user")
    test.assertEqual(roles[-1], "user")
    test.assertTrue(all(first != second for first, second in zip(roles, roles[1:], strict=False)), roles)


class AgentInputOrderTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin_user = make_superuser()
        self.aws_config = AWSCredentialConfig.objects.create(
            name="AWS", is_active=True, access_key_id="key", secret_access_key="secret", default_region="us-west-2"
        )
        self.chat_config = SystemIntelligenceConfig.objects.create(
            name="System Intelligence", is_active=True, default_model_id="model-1", system_prompt="Use tools."
        )
        self.conversation = ChatConversation.objects.create(created_by=self.admin_user)

    def add_message(self, role, content):
        ChatMessage.objects.create(conversation=self.conversation, role=role, content=content)

    def add_pending_action(self):
        return SystemIntelligenceActionRequest.objects.create(
            conversation=self.conversation,
            created_by=self.admin_user,
            action_type=SystemIntelligenceActionRequest.ACTION_DB_UPDATE,
            target_app_label="event",
            target_model="Event",
            target_pk="123",
            title="Update event: Showcase",
            diff=[],
        )

    def prepare(self):
        messages = list(self.conversation.messages.order_by("created_at"))
        return prepare_conversation_context(
            self.conversation,
            messages,
            chat_config=self.chat_config,
            aws_config=self.aws_config,
            model_id="model-1",
            user_id=str(self.admin_user.pk),
        )

    def agent_input(self, prepared_messages):
        """What ``run_agent_invocation`` hands the Agents SDK runner for these prepared messages."""
        sent = []

        class FakeRunner:
            @staticmethod
            def run_streamed(agent, *, input, max_turns, run_config):
                sent.extend(input)

                async def stream_events():
                    return
                    yield  # pragma: no cover - makes this an async generator

                return SimpleNamespace(stream_events=stream_events, context_wrapper=None)

        previous, current = split_history_and_current_message(prepared_messages)

        async def run():
            invocation = run_agent_invocation(
                previous,
                current,
                chat_config=self.chat_config,
                aws_config=self.aws_config,
                model_id="model-1",
                user_id=str(self.admin_user.pk),
                include_temperature=True,
            )
            return [event async for event in invocation]

        with (
            patch(f"{RUNNER}.runner_class", return_value=FakeRunner),
            patch(f"{RUNNER}.build_run_config", return_value=None),
            patch("apps.system_intelligence.services.agents._build_agent", return_value=object()),
        ):
            asyncio.run(run())
        return sent

    def test_a_follow_up_while_an_action_is_pending(self):
        self.add_message("user", "Rename the Spring showcase event.")
        self.add_message("assistant", "I proposed the change.")
        action = self.add_pending_action()
        self.add_message("user", "Also list its tickets.")

        prepared = self.prepare()
        items = self.agent_input(prepared.messages)

        self.assertEqual(prepared.messages[0]["role"], "user")
        _assert_user_first_and_alternating(self, items)
        self.assertIn(str(action.id), items[0]["content"])
        self.assertIn("Rename the Spring showcase event.", items[0]["content"])
        self.assertEqual(items[-1], {"role": "user", "content": "Also list its tickets."})

    def test_a_compacted_conversation_with_a_pending_action(self):
        for index in range(30):
            self.add_message("user" if index % 2 == 0 else "assistant", f"Older message {index} " + "x" * 80)
        action = self.add_pending_action()
        self.add_message("user", "Current question")

        with (
            patch(f"{CONTEXT_MANAGER}.prepare.estimate_context_window", return_value=1000),
            patch(f"{CONTEXT_MANAGER}.summary.summarize_context", return_value="Useful summary"),
        ):
            prepared = self.prepare()
        items = self.agent_input(prepared.messages)

        self.assertTrue(prepared.usage["compacted"])
        self.assertEqual(prepared.messages[0]["role"], "user")
        _assert_user_first_and_alternating(self, items)
        self.assertIn("Useful summary", items[0]["content"])
        self.assertIn(str(action.id), items[0]["content"])
        self.assertEqual(items[-1], {"role": "user", "content": "Current question"})

    def test_a_failed_turn_and_a_leading_reply_still_give_a_valid_input(self):
        messages = [
            {"role": "assistant", "content": "A reply whose question was trimmed away."},
            {"role": "user", "content": "First question"},
            {"role": "user", "content": "Asked again after a failed turn"},
            {"role": "assistant", "content": "The answer."},
            {"role": "user", "content": "Current question"},
        ]

        self.assertEqual(
            normalize_input_messages(messages),
            [
                {"role": "user", "content": "First question\n\nAsked again after a failed turn"},
                {"role": "assistant", "content": "The answer."},
                {"role": "user", "content": "Current question"},
            ],
        )
