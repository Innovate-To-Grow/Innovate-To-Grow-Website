"""The native async chat stream: keep-alives in both phases, context errors, and the provider-callable lookup."""

from types import SimpleNamespace
from unittest.mock import patch

from asgiref.sync import async_to_sync

from apps.system_intelligence.admin.stream import async_events
from apps.system_intelligence.admin.stream.heartbeats import _STREAM_HEARTBEAT
from apps.system_intelligence.models import ChatMessage
from apps.system_intelligence.services.agents.invocation.stream import invoke_system_intelligence_stream_async
from apps.system_intelligence.tests.admin.base import SystemIntelligenceAdminBase

ASYNC_EVENTS = "apps.system_intelligence.admin.stream.async_events"


async def _heartbeat_first(stream):
    """Stand-in for ``_with_heartbeats`` that emits one heartbeat before the wrapped stream."""
    yield _STREAM_HEARTBEAT
    async for item in stream:
        yield item


class AsyncEventStreamTests(SystemIntelligenceAdminBase):
    def setUp(self):
        super().setUp()
        self.messages = [ChatMessage.objects.create(conversation=self.conversation, role="user", content="Hi")]
        self.request = SimpleNamespace(user=self.admin_user)

    def collect(self):
        async def consume():
            stream = async_events._async_event_stream(
                self.request, self.conversation, self.messages, self.chat_config, self.aws_config, "model-x"
            )
            return [chunk async for chunk in stream]

        return "".join(async_to_sync(consume)())

    def test_keep_alives_are_sent_while_preparing_context_and_waiting_for_the_model(self):
        async def provider(*_args, **_kwargs):
            yield {"type": "text", "chunk": "Answer"}

        with (
            patch(f"{ASYNC_EVENTS}._with_heartbeats", side_effect=_heartbeat_first),
            patch(f"{ASYNC_EVENTS}._async_stream_callable", return_value=provider),
        ):
            body = self.collect()

        self.assertEqual(body.count(": keep-alive\n\n"), 2)
        self.assertLess(body.index("event: start"), body.index(": keep-alive"))
        self.assertIn('event: text\ndata: {"chunk": "Answer"}', body)
        self.assertTrue(body.rstrip().splitlines()[-2].startswith("event: done"))
        self.assertEqual(ChatMessage.objects.get(conversation=self.conversation, role="assistant").content, "Answer")

    def test_context_error_is_reported_after_usage_and_the_model_is_not_called(self):
        prepared = SimpleNamespace(usage={"compacted": False}, error="Context too large", messages=[])
        with (
            patch(f"{ASYNC_EVENTS}.prepare_conversation_context", return_value=prepared),
            patch(f"{ASYNC_EVENTS}._async_stream_callable") as stream_callable,
        ):
            body = self.collect()

        self.assertIn('event: context\ndata: {"compacted": false}', body)
        self.assertIn('event: error\ndata: {"error": "Context too large"}', body)
        self.assertNotIn("event: done", body)
        stream_callable.assert_not_called()
        self.assertFalse(ChatMessage.objects.filter(role="assistant").exists())

    def test_empty_usage_is_not_sent(self):
        prepared = SimpleNamespace(usage={}, error="", messages=[])

        async def provider(*_args, **_kwargs):
            yield {"type": "unknown"}

        with (
            patch(f"{ASYNC_EVENTS}.prepare_conversation_context", return_value=prepared),
            patch(f"{ASYNC_EVENTS}._async_stream_callable", return_value=provider),
        ):
            body = self.collect()

        self.assertNotIn("event: context", body)
        self.assertIn("event: done", body)
        self.assertEqual(
            ChatMessage.objects.get(conversation=self.conversation, role="assistant").content, "(empty response)"
        )

    def test_missing_prepared_context_becomes_a_generic_error(self):
        with (
            patch(f"{ASYNC_EVENTS}.prepare_conversation_context", return_value=None),
            patch(f"{ASYNC_EVENTS}._async_stream_callable") as stream_callable,
            self.assertLogs("apps.system_intelligence.admin.stream.helpers", level="ERROR") as logs,
        ):
            body = self.collect()

        self.assertIn("event: error", body)
        self.assertIn("The assistant could not complete this turn", body)
        self.assertNotIn("did not return a result", body)
        self.assertIn("did not return a result", "\n".join(logs.output))
        stream_callable.assert_not_called()

    def test_stream_callable_comes_from_the_agents_package(self):
        self.assertIs(async_events._async_stream_callable(), invoke_system_intelligence_stream_async)
        sentinel = object()
        with patch("apps.system_intelligence.services.agents._invoke_system_intelligence_stream_async", sentinel):
            self.assertIs(async_events._async_stream_callable(), sentinel)
