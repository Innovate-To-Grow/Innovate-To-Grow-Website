"""Branches of the agent stream normalizer: errors, ignored events, dict-shaped items and usage metadata."""

from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.system_intelligence.services.agents.invocation.event_parts import (
    extract_message_text,
    normalize_tool_output,
    result_preview,
    tool_call_arguments,
    tool_call_id,
    tool_call_name,
)
from apps.system_intelligence.services.agents.invocation.events import (
    StreamState,
    metadata_int,
    nested_metadata_int,
    normalize_agent_stream_event,
    usage_event,
)


def _run_item(name="", item_type="", **item):
    return SimpleNamespace(type="run_item_stream_event", name=name, item=SimpleNamespace(type=item_type, **item))


class NormalizeStreamEventTests(SimpleTestCase):
    def test_error_attribute_becomes_error_event(self):
        state = StreamState()
        for event in (SimpleNamespace(error="boom"), SimpleNamespace(error=None, error_message="bad")):
            with self.subTest(event=event):
                result = normalize_agent_stream_event(event, state)
                self.assertEqual(len(result), 1)
                self.assertEqual(result[0]["type"], "error")
                self.assertIn(event.error or event.error_message, result[0]["error"])

    def test_unknown_events_and_items_are_ignored(self):
        state = StreamState()
        self.assertEqual(normalize_agent_stream_event(SimpleNamespace(type="agent_updated_stream_event"), state), [])
        self.assertEqual(normalize_agent_stream_event(_run_item(name="reasoning_item_created"), state), [])
        self.assertEqual(state.streamed_text, "")
        self.assertEqual(state.pending_tool_calls, {})

    def test_raw_events_other_than_text_delta_and_empty_deltas_are_ignored(self):
        state = StreamState()
        other = SimpleNamespace(type="raw_response_event", data=SimpleNamespace(type="response.created"))
        empty = SimpleNamespace(
            type="raw_response_event", data=SimpleNamespace(type="response.output_text.delta", delta=None)
        )
        self.assertEqual(normalize_agent_stream_event(other, state), [])
        self.assertEqual(normalize_agent_stream_event(empty, state), [])
        self.assertEqual(state.streamed_text, "")

    def test_empty_message_output_emits_nothing(self):
        state = StreamState()
        event = _run_item(item_type="message_output_item", raw_item={"content": []})
        self.assertEqual(normalize_agent_stream_event(event, state), [])

    def test_item_type_alone_routes_tool_call_and_output(self):
        state = StreamState()
        raw_call = {"id": "c-1", "name": "search", "arguments": {"q": "x"}}
        self.assertEqual(
            normalize_agent_stream_event(_run_item(item_type="tool_call_item", raw_item=raw_call), state), []
        )
        self.assertEqual(state.pending_tool_calls, {"c-1": {"name": "search", "input": {"q": "x"}}})

        output = _run_item(item_type="tool_call_output_item", raw_item={"call_id": "c-1"}, output="plain text")
        self.assertEqual(
            normalize_agent_stream_event(output, state),
            [{"type": "tool_call", "name": "search", "input": {"q": "x"}, "result_preview": "plain text"}],
        )
        self.assertEqual(state.pending_tool_calls, {})

    def test_output_without_pending_call_falls_back_to_raw_name(self):
        state = StreamState()
        output = _run_item(name="tool_output", raw_item={"call_id": "c-9", "name": "lookup"}, output='{"rows": 2}')
        self.assertEqual(
            normalize_agent_stream_event(output, state),
            [{"type": "tool_call", "name": "lookup", "input": {}, "result_preview": '{"rows": 2}'}],
        )

    def test_non_dict_action_request_is_not_emitted(self):
        state = StreamState()
        output = _run_item(name="tool_output", raw_item={"call_id": "c"}, output={"action_request": "nope"})
        events = normalize_agent_stream_event(output, state)
        self.assertEqual([event["type"] for event in events], ["tool_call"])

    def test_result_preview_is_truncated(self):
        state = StreamState()
        output = _run_item(name="tool_output", raw_item={"call_id": "c"}, output={"result": "x" * 500})
        self.assertEqual(len(normalize_agent_stream_event(output, state)[0]["result_preview"]), 200)


class EventPartTests(SimpleTestCase):
    def test_tool_call_id_prefers_call_id_then_id_then_name_then_random(self):
        self.assertEqual(tool_call_id({"call_id": "a", "id": "b"}), "a")
        self.assertEqual(tool_call_id({"id": "b", "name": "n"}), "b")
        self.assertEqual(tool_call_id(SimpleNamespace(name="n")), "n")
        with patch("apps.system_intelligence.services.agents.invocation.event_parts.uuid.uuid4", return_value="r"):
            self.assertEqual(tool_call_id(None), "r")
            self.assertEqual(tool_call_id({}), "r")

    def test_tool_call_name_defaults_to_unknown(self):
        self.assertEqual(tool_call_name({"name": "x"}), "x")
        self.assertEqual(tool_call_name({}), "unknown")
        self.assertEqual(tool_call_name(object()), "unknown")

    def test_tool_call_arguments_accepts_dicts_and_json_objects_only(self):
        self.assertEqual(tool_call_arguments({"arguments": {"a": 1}}), {"a": 1})
        self.assertEqual(tool_call_arguments(SimpleNamespace(arguments='{"a": 1}')), {"a": 1})
        self.assertEqual(tool_call_arguments({"arguments": "not json"}), {})
        self.assertEqual(tool_call_arguments({"arguments": "[1, 2]"}), {})
        self.assertEqual(tool_call_arguments({"arguments": 5}), {})
        self.assertEqual(tool_call_arguments(None), {})

    def test_normalize_tool_output(self):
        self.assertEqual(normalize_tool_output('{"a": 1}'), {"a": 1})
        self.assertEqual(normalize_tool_output("plain"), "plain")
        self.assertEqual(normalize_tool_output(7), 7)

    def test_extract_message_text_joins_dict_and_object_parts_skipping_empty(self):
        item = SimpleNamespace(raw_item={"content": [{"text": "a"}, {"text": ""}, SimpleNamespace(text="b"), {}]})
        self.assertEqual(extract_message_text(item), "ab")
        self.assertEqual(extract_message_text(SimpleNamespace(raw_item=None)), "")

    def test_result_preview(self):
        self.assertEqual(result_preview({"result": "done"}), "done")
        self.assertEqual(result_preview({"result": 3}), '{"result": 3}')
        self.assertEqual(result_preview("text"), "text")
        self.assertEqual(result_preview(12), "12")


class UsageEventTests(SimpleTestCase):
    def test_none_and_all_zero_usage_produce_no_event(self):
        self.assertIsNone(usage_event(None))
        self.assertIsNone(usage_event(SimpleNamespace(input_tokens=0, output_tokens=0, total_tokens=0)))

    def test_camel_case_dict_usage_and_derived_total(self):
        self.assertEqual(
            usage_event({"inputTokens": 3, "outputTokens": 2}),
            {"type": "usage", "inputTokens": 3, "outputTokens": 2, "totalTokens": 5},
        )

    def test_cached_tokens_are_reported(self):
        usage = SimpleNamespace(
            input_tokens=10, output_tokens=1, total_tokens=11, input_tokens_details=[{"cached_tokens": 6}]
        )
        self.assertEqual(usage_event(usage)["cacheReadInputTokens"], 6)

    def test_metadata_int_reads_model_dump_and_ignores_non_ints(self):
        class Dumpable:
            input_tokens = 99

            def model_dump(self):
                return {"input_tokens": None, "output_tokens": "7"}

        self.assertEqual(metadata_int(Dumpable(), "input_tokens"), 99)
        self.assertEqual(metadata_int(Dumpable(), "output_tokens"), 0)

    def test_nested_metadata_int_shapes(self):
        self.assertEqual(nested_metadata_int(SimpleNamespace(d=[]), "d", "k"), 0)
        self.assertEqual(nested_metadata_int(SimpleNamespace(d=SimpleNamespace(k=4)), "d", "k"), 4)
        self.assertEqual(nested_metadata_int(SimpleNamespace(d={"k": "4"}), "d", "k"), 0)
        self.assertEqual(nested_metadata_int(SimpleNamespace(), "d", "k"), 0)
