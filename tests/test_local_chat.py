import unittest
from omnigent.inner.local_chat import MODELS, events, translate


class LocalChatTests(unittest.TestCase):
    def test_tool_round_trip(self):
        cache = {}
        call = {"id": "abc", "function": {"name": "read", "arguments": "{}"}}
        events_list = list(
            events(
                {"choices": [{"message": {"tool_calls": [call]}, "finish_reason": "tool_calls"}]},
                cache,
            )
        )
        item = events_list[-1]["response"]["output"][0]
        for model in MODELS.values():
            body = translate(
                {
                    "input": [
                        {"role": "user", "content": "inspect"},
                        item,
                        {"type": "function_call_output", "call_id": "abc", "output": "test"},
                    ]
                },
                model,
                cache,
                "max",
            )
            self.assertEqual(body["reasoning_effort"], "max")
            self.assertEqual(body["messages"][-1]["tool_call_id"], "abc")
            self.assertEqual(body["messages"][1]["tool_calls"][0]["id"], "abc")

    def test_fail_closed(self):
        with self.assertRaises(ValueError):
            translate({"input": []}, "deepseek-flash", {}, "ultra")
        with self.assertRaises(ValueError):
            translate(
                {"input": [{"role": "user", "content": [{"type": "input_image"}]}]},
                "deepseek-flash",
                {},
                None,
            )

    def test_default_and_usage(self):
        self.assertNotIn("reasoning_effort", translate({"input": []}, "deepseek-flash", {}, None))
        output = list(
            events(
                {
                    "choices": [{"message": {"content": "yes"}, "finish_reason": "stop"}],
                    "usage": {"total_tokens": 23},
                },
                {},
            )
        )
        self.assertEqual(output[-1]["response"]["usage"]["total_tokens"], 23)
