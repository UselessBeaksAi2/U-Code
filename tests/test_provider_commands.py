# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import os
import tempfile
import unittest
from unittest import mock

from src.core.app import config
from src.core.commands import provider_commands


class ProviderCommandsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"APPDATA": tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        config.save({
            "onboarded": True,
            "providers": {
                "deepseek": {"name": "DeepSeek", "api_key": "sk-secret1234", "model": "deepseek-flash"},
                "groq": {"name": "Groq", "api_key": "gsk-secret", "model": "openai/gpt-oss-120b"},
            },
            "active_provider": "deepseek",
        })

    def run_cmd(self, args, answers=(), keys=()):
        answer_iter = iter(answers)
        key_iter = iter(keys)
        with mock.patch("builtins.input", side_effect=lambda prompt="": next(answer_iter)), \
             mock.patch.object(provider_commands, "getpass", side_effect=lambda prompt="": next(key_iter)), \
             mock.patch("builtins.print") as printed:
            provider_commands.run(args)
        return "\n".join(str(call.args[0]) for call in printed.call_args_list if call.args)

    def test_usage(self):
        self.assertIn("/providers installed", self.run_cmd(""))

    def test_installed(self):
        text = self.run_cmd("installed")
        self.assertIn("DeepSeek", text)
        self.assertIn("deepseek-flash", text)
        self.assertIn("(active)", text)
        self.assertNotIn("sk-secret1234", text)

    def test_change(self):
        text = self.run_cmd("change", answers=["2"])
        self.assertIn("Groq", text)
        self.assertEqual(config.load()["active_provider"], "groq")

    def test_uninstall_active(self):
        text = self.run_cmd("uninstall", answers=["1"])
        self.assertIn("Uninstalled DeepSeek", text)
        data = config.load()
        self.assertNotIn("deepseek", data["providers"])
        self.assertEqual(data["active_provider"], "groq")

    def test_key_ok(self):
        with mock.patch.object(provider_commands.providers, "check_key", return_value="ok"):
            text = self.run_cmd("key", answers=["1"], keys=["new-key"])
        self.assertIn("Key updated for DeepSeek", text)
        self.assertEqual(config.load()["providers"]["deepseek"]["api_key"], "new-key")

    def test_key_rejected(self):
        with mock.patch.object(provider_commands.providers, "check_key", return_value="rejected"):
            text = self.run_cmd("key", answers=["1"], keys=["bad-key"])
        self.assertIn("expired", text)
        self.assertEqual(config.load()["providers"]["deepseek"]["api_key"], "sk-secret1234")

    def test_key_local_needs_no_key(self):
        data = config.load()
        data["providers"]["local"] = {
            "name": "Local (llama.cpp)", "api_key": "", "model": "m",
            "base_url": "http://127.0.0.1:9001/v1",
        }
        config.save(data)
        text = self.run_cmd("key", answers=["3"])
        self.assertIn("needs no API key", text)
        text = self.run_cmd("info")
        self.assertIn("none needed", text)
        self.assertIn("http://127.0.0.1:9001/v1", text)

    def test_key_uses_saved_base_url(self):
        data = config.load()
        data["providers"]["deepseek"]["base_url"] = "http://127.0.0.1:9999/v1"
        config.save(data)
        with mock.patch.object(provider_commands.providers, "check_key", return_value="ok") as check:
            self.run_cmd("key", answers=["1"], keys=["new-key"])
        self.assertEqual(check.call_args[0][0]["base_url"], "http://127.0.0.1:9999/v1")

    def test_fallback_set_and_clear(self):
        text = self.run_cmd("fallback", answers=["2"])
        self.assertIn("Groq", text)
        self.assertEqual(config.load()["fallback_provider"], "groq")
        self.run_cmd("fallback", answers=["0"])
        self.assertIsNone(config.load()["fallback_provider"])

    def test_info_masks_key(self):
        text = self.run_cmd("info")
        self.assertIn("...1234", text)
        self.assertNotIn("sk-secret1234", text)
        self.assertIn("Fallback provider: none", text)

    def test_unknown_option(self):
        self.assertIn("Unknown /providers option", self.run_cmd("bogus"))

    def test_free_mark_in_lists(self):
        text = self.run_cmd("installed")
        self.assertIn("Groq [Free]", text)
        self.assertNotIn("DeepSeek [Free]", text)
        self.assertIn("Groq [Free]", self.run_cmd("info"))
        self.assertIn("Groq [Free]", self.run_cmd("change", answers=[""]))
        self.assertIn("Groq [Free]", self.run_cmd("fallback", answers=[""]))

    def test_key_error_gives_freellmapi_hint(self):
        data = config.load()
        data["providers"]["freellmapi"] = {"name": "FreeLLMAPI", "api_key": "old", "model": "auto"}
        config.save(data)
        with mock.patch.object(provider_commands.providers, "check_key", return_value="error"):
            text = self.run_cmd("key", answers=["3"], keys=["new-key"])
        self.assertIn("Make sure FreeLLMAPI is running at http://localhost:3001", text)
        self.assertEqual(config.load()["providers"]["freellmapi"]["api_key"], "old")


if __name__ == "__main__":
    unittest.main()
