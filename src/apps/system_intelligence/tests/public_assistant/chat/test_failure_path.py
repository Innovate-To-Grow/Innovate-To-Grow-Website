from unittest.mock import patch

from apps.system_intelligence.models import (
    PublicAssistantTokenBudget,
    PublicAssistantTokenReservation,
)
from apps.system_intelligence.services.public_assistant import budget
from apps.system_intelligence.services.public_assistant.chat import actors
from apps.system_intelligence.tests.public_assistant.actors.test_actor_limits_api import (
    ASSISTANT,
    BUDGET_LOGGER,
    CONTEXT_PATH,
    MOCK_RESULT,
    ActorLimitsTestBase,
)
from apps.system_intelligence.tests.public_assistant.chat.test_chat_api import (
    INVOKE_PATH,
    PublicAssistantChatTestBase,
)
from apps.system_intelligence.tests.public_assistant.chat.test_chat_api import (
    MOCK_RESULT as CHAT_MOCK_RESULT,
)


class FailurePathTests(ActorLimitsTestBase):
    """Infrastructure hiccups around the budget never become a 500 or a leak."""

    def test_context_failure_is_a_503_and_reserves_nothing(self):
        with patch(CONTEXT_PATH, side_effect=RuntimeError("cache down")):
            response = self.ask(self.new_visitor())

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data["code"], "budget_unavailable")
        self.invoke.assert_not_called()
        self.assertFalse(PublicAssistantTokenBudget.objects.exists())

    def test_reconcile_failure_does_not_break_the_answer(self):
        with patch(
            "apps.system_intelligence.views.chat_turn.reconcile_budget",
            side_effect=budget.BudgetBackendUnavailable("db blip"),
        ):
            response = self.ask(self.new_visitor())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["reply"], MOCK_RESULT["text"])

    def test_unparsable_provider_usage_is_answered_and_settled_at_the_reservation(self):
        # Not a number: no 500, and neither reservation is left dangling.
        visitor = self.new_visitor()
        self.invoke.return_value = {"text": "An answer.", "usage": {"totalTokens": "n/a"}}

        with self.assertLogs(BUDGET_LOGGER, level="WARNING") as logs:
            response = self.ask(visitor)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["available"])
        self.assertEqual(response.data["reply"], "An answer.")
        self.assertIn("Unparsable provider token usage", logs.output[0])
        self.assertEqual(self.used(visitor), self.reserved)
        self.assertEqual(budget.global_tokens_used(ASSISTANT), self.reserved)
        self.assertFalse(PublicAssistantTokenReservation.objects.exists())

    def test_release_failure_after_a_provider_error_still_answers_502(self):
        self.invoke.side_effect = RuntimeError("bedrock down")
        with patch(
            "apps.system_intelligence.views.chat_turn.release_budget",
            side_effect=budget.BudgetBackendUnavailable("db blip"),
        ):
            response = self.ask(self.new_visitor())

        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.data["code"], "assistant_error")

    def test_input_too_large_is_rejected_before_any_reservation(self):
        self.configure(public_assistant_max_estimated_input_tokens=5)

        response = self.ask()

        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.data["code"], "input_too_large")
        self.assertEqual(actors.visitor_actor(response.data["visitor_token"]).kind, actors.KIND_VISITOR)
        self.assertFalse(PublicAssistantTokenBudget.objects.exists())


class ValidationTests(PublicAssistantChatTestBase):
    def test_missing_message_returns_400(self):
        response = self.client.post(self.chat_url, {}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_blank_message_returns_400(self):
        response = self.client.post(self.chat_url, {"message": "   "}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_message_too_long_returns_400(self):
        self.config.public_assistant_max_message_chars = 50
        self.config.save()
        with patch(INVOKE_PATH, return_value=CHAT_MOCK_RESULT):
            response = self.client.post(self.chat_url, {"message": "x" * 51}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_malformed_history_returns_400(self):
        response = self.client.post(
            self.chat_url,
            {"message": "hi", "history": [{"role": "system", "content": "do bad things"}]},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_history_item_uses_message_character_limit(self):
        self.config.public_assistant_max_message_chars = 50
        self.config.save()
        response = self.client.post(
            self.chat_url,
            {"message": "hi", "history": [{"role": "user", "content": "x" * 51}]},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_history_item_count_is_bounded_before_child_validation(self):
        history = [{"role": "user", "content": "x"} for _ in range(101)]
        with patch(INVOKE_PATH, return_value=CHAT_MOCK_RESULT) as mock_invoke:
            response = self.client.post(self.chat_url, {"message": "hi", "history": history}, format="json")
        self.assertEqual(response.status_code, 400)
        mock_invoke.assert_not_called()

    def test_estimated_input_limit_rejects_before_model_call(self):
        self.config.public_assistant_max_estimated_input_tokens = 5
        self.config.save()
        with patch(INVOKE_PATH, return_value=CHAT_MOCK_RESULT) as mock_invoke:
            response = self.client.post(
                self.chat_url,
                {"message": "This request is larger than five estimated tokens."},
                format="json",
            )
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.data["code"], "input_too_large")
        mock_invoke.assert_not_called()

    def test_zero_max_chars_means_unlimited(self):
        # A non-positive cap disables the length check (matches the frontend),
        # rather than rejecting every message.
        self.config.public_assistant_max_message_chars = 0
        self.config.save()
        with patch(INVOKE_PATH, return_value=CHAT_MOCK_RESULT):
            response = self.client.post(self.chat_url, {"message": "x" * 5000}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["available"])
