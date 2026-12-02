"""The ASGI chat stream runs each step of the agent stream in its own task (``_with_heartbeats``).

The agent stream sets the chat's action context (conversation and user ids) when it starts and resets it when it ends.
Every step must see that context and the reset must work, or every turn ends in an error and the reply is never saved.
"""

import asyncio
import contextvars
from io import BytesIO
from unittest.mock import patch

from asgiref.sync import async_to_sync
from django.core.cache import cache
from django.core.handlers.asgi import ASGIRequest
from django.test import SimpleTestCase

from apps.system_intelligence.admin.stream.heartbeats import _STREAM_HEARTBEAT, _with_heartbeats
from apps.system_intelligence.admin.stream.send import build_stream_response
from apps.system_intelligence.models import ChatMessage
from apps.system_intelligence.services.actions.engine.context import ACTION_CONVERSATION_ID, ACTION_USER_ID
from apps.system_intelligence.tests.admin.base import SystemIntelligenceAdminBase

RUN_PATH = "apps.system_intelligence.services.agents.invocation.stream.run_agent_invocation"
_PROBE = contextvars.ContextVar("heartbeat_context_probe", default=None)


async def _stream_that_sets_a_context_variable(closed):
    token = _PROBE.set("set by the first step")
    try:
        await asyncio.sleep(0.03)  # long enough for a heartbeat
        yield _PROBE.get()
        yield _PROBE.get()
    finally:
        _PROBE.reset(token)  # raised ValueError when each step had its own context
        closed.append(True)


async def _items(stream):
    return [item async for item in stream if item is not _STREAM_HEARTBEAT]


class HeartbeatStepsShareOneContextTests(SimpleTestCase):
    def test_a_variable_set_in_the_first_step_is_seen_later_and_reset_at_the_end(self):
        closed = []

        async def consume():
            items = await _items(_with_heartbeats(_stream_that_sets_a_context_variable(closed), heartbeat_seconds=0.01))
            return items, _PROBE.get()

        items, after = asyncio.run(consume())

        self.assertEqual(items, ["set by the first step", "set by the first step"])
        self.assertEqual(closed, [True])
        self.assertIsNone(after)  # nothing leaks into the consumer's context

    def test_closing_the_stream_early_resets_the_variable_without_an_error(self):
        closed = []

        async def consume():
            stream = _with_heartbeats(_stream_that_sets_a_context_variable(closed), heartbeat_seconds=0.01)
            first = await anext(stream)
            while first is _STREAM_HEARTBEAT:
                first = await anext(stream)
            await stream.aclose()
            return first, _PROBE.get()

        first, after = asyncio.run(consume())

        self.assertEqual(first, "set by the first step")
        self.assertEqual(closed, [True])
        self.assertIsNone(after)


def _asgi_send_request(user):
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "POST",
        "path": "/admin/system-intelligence/send/",
        "raw_path": b"/admin/system-intelligence/send/",
        "query_string": b"",
        "headers": [],
        "server": ("testserver", 80),
        "client": ("127.0.0.1", 50000),
        "scheme": "http",
    }
    request = ASGIRequest(scope, BytesIO())
    request.user = user
    return request


async def _consume(response):
    return [chunk.decode() async for chunk in response.streaming_content]


class AsgiTurnWithTheRealAgentStreamTests(SystemIntelligenceAdminBase):
    """``build_stream_response`` on ASGI with the real agent stream; only the model run is faked."""

    def setUp(self):
        super().setUp()
        cache.clear()

    def test_the_turn_ends_with_done_and_saves_the_reply(self):
        ChatMessage.objects.create(conversation=self.conversation, role="user", content="Hello")
        seen_context = []

        async def fake_run_agent_invocation(previous_messages, user_message, **kwargs):
            for chunk in ("Hello", " world"):
                seen_context.append((ACTION_CONVERSATION_ID.get(), ACTION_USER_ID.get()))
                yield {"type": "text", "chunk": chunk}
            yield {"type": "usage", "inputTokens": 2, "outputTokens": 3, "totalTokens": 5}

        with patch(RUN_PATH, new=fake_run_agent_invocation):
            response = build_stream_response(_asgi_send_request(self.admin_user), self.conversation)
            frames = async_to_sync(_consume)(response)

        events = [frame.split("\n", 1)[0] for frame in frames if frame.startswith("event: ")]
        self.assertNotIn("event: error", events)
        self.assertEqual(events[-1], "event: done")
        assistant = ChatMessage.objects.get(conversation=self.conversation, role="assistant")
        self.assertEqual(assistant.content, "Hello world")
        self.assertEqual(assistant.token_usage["totalTokens"], 5)
        expected = (str(self.conversation.pk), str(self.admin_user.pk))
        self.assertEqual(seen_context, [expected, expected])
