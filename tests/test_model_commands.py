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

from src.core import providers
from src.core.app import config
from src.core.commands import model_commands

MODELS = ["deepseek-flash", "deepseek-reasoner"]


class ModelCommandsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"APPDATA": tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        config.save({
            "onboarded": True,
            "providers": {
                "deepseek": {"name": "DeepSeek", "api_key": "sk-secret", "model": "deepseek-flash"},
            },
            "active_provider": "deepseek",
        })

    def run_cmd(self, args, answers=(), list_effect=None):
        answer_iter = iter(answers)
        if list_effect is None:
            list_effect = mock.Mock(return_value=MODELS)
        with mock.patch("builtins.input", side_effect=lambda prompt="": next(answer_iter)), \
             mock.patch.object(model_commands.providers, "list_models", list_effect), \
             mock.patch("builtins.print") as printed:
            model_commands.run(args)
        return "\n".join(str(call.args[0]) for call in printed.call_args_list if call.args)

    def test_list(self):
        text = self.run_cmd("")
        self.assertIn("deepseek-flash (current)", text)
        self.assertIn("deepseek-reasoner", text)

    def test_change(self):
        text = self.run_cmd("change", answers=["2"])
        self.assertIn("Model set to deepseek-reasoner", text)
        self.assertEqual(config.load()["providers"]["deepseek"]["model"], "deepseek-reasoner")

    def test_fallback(self):
        text = self.run_cmd("fallback", answers=["2"])
        self.assertIn("Fallback model: deepseek-reasoner", text)
        self.assertEqual(config.load()["fallback_model"], "deepseek-reasoner")
        self.run_cmd("fallback", answers=["0"])
        self.assertIsNone(config.load()["fallback_model"])

    def test_info(self):
        text = self.run_cmd("info")
        self.assertIn("Provider: DeepSeek", text)
        self.assertIn("Model: deepseek-flash", text)
        self.assertIn("Fallback model: none", text)

    def test_info_marks_free_provider(self):
        data = config.load()
        data["providers"]["freellmapi"] = {"name": "FreeLLMAPI", "api_key": "k", "model": "auto"}
        data["active_provider"] = "freellmapi"
        config.save(data)
        text = self.run_cmd("info")
        self.assertIn("Provider: FreeLLMAPI [Free]", text)
        self.assertIn("Default model for FreeLLMAPI: auto", text)

    def test_list_error(self):
        effect = mock.Mock(side_effect=providers.ProviderError("HTTP 401 Unauthorized", 401, "http"))
        text = self.run_cmd("", list_effect=effect)
        self.assertIn("DeepSeek rejected your API key", text)

    def test_unknown_option(self):
        self.assertIn("Unknown /models option", self.run_cmd("bogus"))


if __name__ == "__main__":
    unittest.main()
