"""``ensure_context_summary``: when the rolling summary is reused, extended, forced or replaced by a fallback."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from django.core.cache import cache
from django.test import TestCase

from apps.core.models import AWSCredentialConfig
from apps.event.tests.helpers import make_superuser
from apps.system_intelligence.models import ChatConversation, ChatMessage, SystemIntelligenceConfig
from apps.system_intelligence.services.agents.context_manager.summary import (
    ensure_context_summary,
    summarize_context,
    unsummarized_candidates,
)

SUMMARY = "apps.system_intelligence.services.agents.context_manager.summary"


class EnsureContextSummaryTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_superuser()
        self.aws = AWSCredentialConfig.objects.create(
            name="AWS", is_active=True, access_key_id="k", secret_access_key="s"
        )
        self.config = SystemIntelligenceConfig.objects.create(
            name="SI", is_active=True, default_model_id="model-x", system_prompt="Use tools."
        )
        self.conversation = ChatConversation.objects.create(created_by=self.user)
        self.messages = [
            ChatMessage.objects.create(conversation=self.conversation, role="user", content=f"message {i}")
            for i in range(3)
        ]

    def ensure(self, candidates, force=False):
        return ensure_context_summary(
            self.conversation,
            candidates,
            chat_config=self.config,
            aws_config=self.aws,
            model_id="model-x",
            user_id=str(self.user.pk),
            force=force,
        )

    def summarize_through(self, message, text="Old summary"):
        self.conversation.context_summary = text
        self.conversation.context_summary_through_message = message
        self.conversation.save()

    def test_no_candidates_returns_existing_summary_untouched(self):
        self.summarize_through(self.messages[0], "  Kept  ")
        with patch(f"{SUMMARY}.summarize_context") as summarize:
            summary, meta = self.ensure([])
        summarize.assert_not_called()
        self.assertEqual(summary, "Kept")
        self.assertTrue(meta["summary_used"])
        self.assertFalse(meta["summary_updated"])
        self.assertEqual(meta["summary_through_message_id"], str(self.messages[0].pk))

    def test_everything_already_summarized_is_reused_unless_forced(self):
        self.summarize_through(self.messages[-1])
        with patch(f"{SUMMARY}.summarize_context") as summarize:
            summary, meta = self.ensure(self.messages)
        summarize.assert_not_called()
        self.assertEqual((summary, meta["summary_updated"]), ("Old summary", False))

    def test_force_resummarizes_all_candidates(self):
        self.summarize_through(self.messages[-1])
        with patch(f"{SUMMARY}.summarize_context", return_value="Fresh") as summarize:
            summary, meta = self.ensure(self.messages, force=True)
        self.assertEqual(summary, "Fresh")
        self.assertEqual(meta["summarized_messages"], 3)
        self.assertIn("message 0", summarize.call_args.kwargs["new_context"])
        self.assertEqual(summarize.call_args.kwargs["existing_summary"], "Old summary")

    def test_only_messages_after_the_checkpoint_are_summarized(self):
        self.summarize_through(self.messages[0])
        with patch(f"{SUMMARY}.summarize_context", return_value="Extended") as summarize:
            summary, meta = self.ensure(self.messages)
        self.assertEqual(meta["summarized_messages"], 2)
        self.assertNotIn("message 0", summarize.call_args.kwargs["new_context"])
        self.conversation.refresh_from_db()
        self.assertEqual(self.conversation.context_summary, "Extended")
        self.assertEqual(self.conversation.context_summary_through_message_id, self.messages[-1].pk)

    def test_failed_summarizer_falls_back_to_raw_text(self):
        with (
            patch(f"{SUMMARY}.summarize_context", side_effect=RuntimeError("provider down")),
            self.assertLogs(SUMMARY, level="ERROR"),
        ):
            summary, meta = self.ensure(self.messages)
        self.assertTrue(meta["summary_failed"])
        self.assertTrue(meta["summary_updated"])
        self.assertIn("message 2", summary)


class UnsummarizedCandidatesTests(TestCase):
    def test_checkpoint_outside_candidates_keeps_all(self):
        candidates = [SimpleNamespace(pk="a"), SimpleNamespace(pk="b")]
        conversation = SimpleNamespace(context_summary="x", context_summary_through_message_id="zzz")
        self.assertEqual(unsummarized_candidates(conversation, candidates), candidates)
        blank = SimpleNamespace(context_summary="  ", context_summary_through_message_id="a")
        self.assertEqual(unsummarized_candidates(blank, candidates), candidates)
        last = SimpleNamespace(context_summary="x", context_summary_through_message_id="b")
        self.assertEqual(unsummarized_candidates(last, candidates), [])


class SummarizeContextTests(TestCase):
    def setUp(self):
        self.config = SimpleNamespace(system_prompt="", temperature=0.2, default_provider=None)

    def run_with(self, text):
        runner = AsyncMock(return_value=SimpleNamespace(text=text))
        with patch(f"{SUMMARY}.run_tool_free_agent_async", runner):
            result = summarize_context(
                existing_summary="",
                new_context="ctx",
                chat_config=self.config,
                aws_config=None,
                model_id="m",
                user_id="u",
            )
        return result, runner

    def test_returns_stripped_model_text(self):
        result, runner = self.run_with("  A summary \n")
        self.assertEqual(result, "A summary")
        self.assertIn("Existing summary:\n(none)", runner.call_args.kwargs["input_data"])

    def test_empty_model_text_is_an_error(self):
        with self.assertRaisesMessage(ValueError, "empty response"):
            self.run_with("   ")
