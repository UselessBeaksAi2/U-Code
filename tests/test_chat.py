# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import unittest
from unittest import mock

from src.core import providers
from src.core.app import config
from src.core.runtime import chat


def config_data(**extra):
    data = {
        "providers": {
            "deepseek": {"name": "DeepSeek", "api_key": "k1", "model": "deepseek-flash"},
            "groq": {"name": "Groq", "api_key": "k2", "model": "openai/gpt-oss-120b"},
        },
        "active_provider": "deepseek",
    }
    data.update(extra)
    return data


class ChatTest(unittest.TestCase):
    def test_no_provider(self):
        with mock.patch.object(config, "load", return_value={"providers": {}}):
            with self.assertRaises(chat.ChatError):
                chat.send("hi", [])

    def test_success_and_history(self):
        history = []
        with mock.patch.object(config, "load", return_value=config_data()), \
             mock.patch.object(providers, "complete", return_value="[U] hi") as complete:
            answer = chat.send("hello", history)
        self.assertEqual(answer, "[U] hi")
        self.assertEqual(history, [{"role": "user", "content": "hello"}, {"role": "assistant", "content": "[U] hi"}])
        args = complete.call_args[0]
        self.assertEqual(args[0]["id"], "deepseek")
        self.assertEqual(args[2], "deepseek-flash")
        self.assertEqual(args[4], [{"role": "user", "content": "hello"}])

    def test_local_provider_without_key(self):
        data = {
            "providers": {"local": {
                "name": "Local (llama.cpp)", "api_key": "", "model": "MyModel",
                "base_url": "http://127.0.0.1:9001/v1",
            }},
            "active_provider": "local",
        }
        with mock.patch.object(config, "load", return_value=data), \
             mock.patch.object(providers, "complete", return_value="[U] local hi") as complete:
            answer = chat.send("hello", [])
        self.assertEqual(answer, "[U] local hi")
        provider, key, model = complete.call_args[0][:3]
        self.assertEqual(provider["base_url"], "http://127.0.0.1:9001/v1")
        self.assertEqual(key, "")
        self.assertEqual(model, "MyModel")

    def test_fallback_model(self):
        data = config_data(fallback_model="deepseek-alt")
        with mock.patch.object(config, "load", return_value=data), \
             mock.patch.object(
                 providers, "complete", side_effect=[providers.ProviderError("down"), "[U] ok"]
             ) as complete:
            answer = chat.send("hi", [])
        self.assertEqual(answer, "[U] ok")
        self.assertEqual([call[0][2] for call in complete.call_args_list], ["deepseek-flash", "deepseek-alt"])

    def test_fallback_provider(self):
        data = config_data(fallback_provider="groq")
        with mock.patch.object(config, "load", return_value=data), \
             mock.patch.object(
                 providers, "complete", side_effect=[providers.ProviderError("down"), "[U] groq"]
             ) as complete:
            answer = chat.send("hi", [])
        self.assertEqual(answer, "[U] groq")
        self.assertEqual([call[0][0]["id"] for call in complete.call_args_list], ["deepseek", "groq"])

    def test_nvidia_403_hint(self):
        data = {
            "providers": {"nvidia": {"name": "NVIDIA", "api_key": "nvapi-x", "model": "m"}},
            "active_provider": "nvidia",
        }
        failure = providers.ProviderError("HTTP 403 Forbidden: Authorization failed", 403, "http")
        with mock.patch.object(config, "load", return_value=data), \
             mock.patch.object(providers, "complete", side_effect=failure):
            with self.assertRaises(chat.ChatError) as ctx:
                chat.send("hi", [])
        self.assertIn("refused the request", str(ctx.exception))
        self.assertIn("Public API Endpoints", str(ctx.exception))

    def test_failures_list_every_provider(self):
        data = config_data(fallback_provider="groq")
        failures = [
            providers.ProviderError("HTTP 429 Too Many Requests", 429, "http"),
            providers.ProviderError("HTTP 401 Unauthorized", 401, "http"),
        ]
        with mock.patch.object(config, "load", return_value=data), \
             mock.patch.object(providers, "complete", side_effect=failures):
            with self.assertRaises(chat.ChatError) as ctx:
                chat.send("hi", [])
        text = str(ctx.exception)
        self.assertIn("DeepSeek rate limit", text)
        self.assertIn("Groq rejected your API key", text)

    def test_stream_callback_is_passed(self):
        seen = []
        with mock.patch.object(config, "load", return_value=config_data()), \
             mock.patch.object(providers, "complete", return_value="[U] hi") as complete:
            chat.send("hello", [], seen.append)
        self.assertEqual(complete.call_args[0][5], seen.append)

    def test_compact_replaces_history(self):
        history = [
            {"role": "user", "content": "my code fails"},
            {"role": "assistant", "content": "[U] show me the error"},
        ]
        with mock.patch.object(config, "load", return_value=config_data()), \
             mock.patch.object(providers, "complete", return_value="User code fails.") as complete:
            summary = chat.compact(history)
        self.assertEqual(summary, "User code fails.")
        self.assertEqual(len(history), 1)
        self.assertIn("User code fails.", history[0]["content"])
        sent_messages = complete.call_args[0][4]
        self.assertEqual(len(sent_messages), 3)
        self.assertIn(chat.COMPACT_PROMPT, sent_messages[-1]["content"])

    def test_compact_extra_instructions(self):
        history = [{"role": "user", "content": "hi"}]
        with mock.patch.object(config, "load", return_value=config_data()), \
             mock.patch.object(providers, "complete", return_value="short") as complete:
            chat.compact(history, "focus on the API")
        self.assertIn("focus on the API", complete.call_args[0][4][-1]["content"])

    def test_compact_empty_history(self):
        with self.assertRaises(chat.ChatError):
            chat.compact([])

    def test_compact_failure_keeps_history(self):
        history = [{"role": "user", "content": "hi"}]
        with mock.patch.object(config, "load", return_value=config_data()), \
             mock.patch.object(providers, "complete", side_effect=providers.ProviderError("down")):
            with self.assertRaises(chat.ChatError):
                chat.compact(history)
        self.assertEqual(len(history), 1)

    def test_context_helpers(self):
        messages = [{"role": "user", "content": "abcd" * 500}]
        self.assertEqual(chat.estimate_tokens(messages), 500)
        self.assertEqual(chat.context_limit(config_data()), 100000)
        local = config_data(active_provider="local")
        local["local"] = {"context": 8192}
        self.assertEqual(chat.context_limit(local), 8192)
        self.assertEqual(chat.context_limit({"active_provider": "local", "local": {}}), 100000)
        info = chat.context_usage(messages, local)
        self.assertEqual(info, {"tokens": 500, "limit": 8192, "percent": 6, "messages": 1})
        lines = chat.context_lines(messages, {"active_provider": "local", "local": {"context": 2000}})
        self.assertEqual(lines[0], "Context: 500 / 2000 tokens (25%)")
        self.assertEqual(lines[1], "Messages: 1")

    def _local_data(self, context):
        data = config_data(active_provider="local")
        data["local"] = {"context": context}
        data["providers"]["local"] = {
            "name": "Local (llama.cpp)", "api_key": "", "model": "m",
            "base_url": "http://127.0.0.1:8080/v1",
        }
        return data

    def test_auto_compact_threshold(self):
        local = self._local_data(1000)
        history = [{"role": "user", "content": "a" * 2800}]
        with mock.patch.object(config, "load", return_value=local), \
             mock.patch.object(providers, "complete") as complete:
            self.assertFalse(chat.auto_compact(history, local))
        complete.assert_not_called()
        history.append({"role": "assistant", "content": "b" * 400})
        with mock.patch.object(config, "load", return_value=local), \
             mock.patch.object(providers, "complete", return_value="short summary"):
            self.assertTrue(chat.auto_compact(history, local))
        self.assertEqual(len(history), 1)
        self.assertIn("short summary", history[0]["content"])
        with mock.patch.object(config, "load", return_value=local):
            self.assertFalse(chat.auto_compact([], local))

    def test_auto_compact_failure_keeps_history(self):
        local = self._local_data(1000)
        history = [{"role": "user", "content": "a" * 4000}]
        with mock.patch.object(config, "load", return_value=local), \
             mock.patch.object(providers, "complete", side_effect=providers.ProviderError("down")):
            with self.assertRaises(chat.ChatError):
                chat.auto_compact(history, local)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["content"], "a" * 4000)

    def test_compact_trims_history_to_fit(self):
        local = self._local_data(2000)
        history = [
            {"role": "user", "content": "old " * 2500},
            {"role": "assistant", "content": "recent reply"},
        ]
        with mock.patch.object(config, "load", return_value=local), \
             mock.patch.object(providers, "complete", return_value="summary") as complete:
            chat.compact(history)
        sent = complete.call_args[0][4]
        self.assertEqual(len(sent), 2)
        self.assertEqual(sent[0]["content"], "recent reply")
        self.assertEqual(sent[1]["content"], chat.COMPACT_PROMPT)

    def test_image_content_estimate_and_compaction(self):
        messages = [{"role": "user", "content": [
            {"type": "text", "text": "abcd" * 100},
            {"type": "image", "data": "x"},
        ]}]
        self.assertEqual(chat.estimate_tokens(messages), (400 + 3200) // 4)
        history = [
            {"role": "user", "content": [{"type": "text", "text": "look at this"}, {"type": "image", "data": "x"}]},
            {"role": "assistant", "content": "ok"},
        ]
        with mock.patch.object(config, "load", return_value=config_data()), \
             mock.patch.object(providers, "complete", return_value="short") as complete:
            chat.compact(history)
        sent = complete.call_args[0][4]
        self.assertTrue(all(isinstance(item["content"], str) for item in sent))
        self.assertIn("[screenshot]", sent[0]["content"])
        self.assertIn("look at this", sent[0]["content"])

    def test_all_fail(self):
        data = config_data(fallback_provider="groq")
        with mock.patch.object(config, "load", return_value=data), \
             mock.patch.object(providers, "complete", side_effect=providers.ProviderError("down")):
            with self.assertRaises(chat.ChatError):
                chat.send("hi", [])


if __name__ == "__main__":
    unittest.main()
