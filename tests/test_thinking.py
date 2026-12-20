# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import io
import json
import unittest
from unittest import mock

from src.core import providers
from src.core.runtime import chat
from src.ui.thinking import ThinkingView


def fake_write():
    out = []
    return out, lambda text: out.append(text)


class ThinkingViewTest(unittest.TestCase):
    def test_no_thinking_prints_nothing(self):
        out, write = fake_write()
        view = ThinkingView(write)
        view.finish()
        view.toggle()
        self.assertEqual(out, [])

    def test_collapsed_status_and_finish(self):
        out, write = fake_write()
        view = ThinkingView(write)
        view.on_thinking("first ")
        view.on_thinking("second")
        text = "".join(out)
        self.assertIn("Thinking... ", text)
        self.assertIn("▸ (Tab to open)", text)
        self.assertNotIn("first", text)
        self.assertNotIn("second", text)
        view.finish()
        self.assertIn("type /thinking to open", out[-1])
        self.assertEqual(view.text, "first second")

    def test_toggle_shows_thinking_live(self):
        out, write = fake_write()
        view = ThinkingView(write)
        view.on_thinking("plan A")
        view.toggle()
        self.assertIn("Thinking... ▾ (Tab to close)", out[-2])
        self.assertIn("plan A", out[-1])
        view.on_thinking(" then B")
        self.assertEqual(out[-1].strip().endswith("\x1b[0m"), True)
        self.assertIn(" then B", out[-1])
        view.finish()
        self.assertIn("▾", out[-1])
        self.assertFalse(view.active)


class ThinkingPlumbingTest(unittest.TestCase):
    def test_stream_separates_reasoning_from_answer(self):
        chunks = [
            b'data: {"choices":[{"delta":{"reasoning_content":"hmm "}}]}\n',
            b'data: {"choices":[{"delta":{"reasoning_content":"ok"}}]}\n',
            b'data: {"choices":[{"delta":{"content":"[U] hi"}}]}\n',
            b"data: [DONE]\n",
        ]
        thoughts, answers = [], []
        with mock.patch.object(providers.urllib.request, "urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value = iter(chunks)
            out = providers.complete(
                providers.get("deepseek"), "k", "m", "sys", [{"role": "user", "content": "yo"}],
                on_text=answers.append, on_thinking=thoughts.append,
            )
        self.assertEqual(out, "[U] hi")
        self.assertEqual(thoughts, ["hmm ", "ok"])
        self.assertEqual(answers, ["[U] hi"])

    def test_chat_send_passes_thinking_callback(self):
        data = {"providers": {"deepseek": {"name": "DeepSeek", "api_key": "k", "model": "m"}}, "active_provider": "deepseek"}
        seen = []
        with mock.patch.object(chat.config, "load", return_value=data), \
             mock.patch.object(providers, "complete", side_effect=lambda *args: (seen.append(args), "ok")[1]):
            chat.send("hi", [], lambda piece: None, lambda piece: None)
        self.assertTrue(callable(seen[0][6]))


if __name__ == "__main__":
    unittest.main()
