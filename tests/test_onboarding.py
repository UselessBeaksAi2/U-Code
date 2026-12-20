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

from src.core.app import config, onboarding


class OnboardingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"APPDATA": tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_flow(self, answers, keys, statuses):
        answer_iter = iter(answers)
        key_iter = iter(keys)
        with mock.patch("builtins.input", side_effect=lambda prompt="": next(answer_iter)), \
             mock.patch.object(onboarding, "getpass", side_effect=lambda prompt="": next(key_iter)), \
             mock.patch.object(onboarding.providers, "check_key", side_effect=statuses), \
             mock.patch("builtins.print") as printed:
            onboarding.run()
        return "\n".join(str(call.args[0]) for call in printed.call_args_list if call.args)

    def test_first_time_not_onboarded(self):
        self.assertFalse(config.is_onboarded())

    def test_full_flow(self):
        text = self.run_flow(["Alex", "anthropic", "finish"], ["bad", "good"], ["rejected", "ok"])
        self.assertIn("expired", text)
        self.assertIn("Key accepted", text)
        self.assertTrue(config.is_onboarded())
        data = config.load()
        self.assertEqual(data["name"], "Alex")
        self.assertEqual(data["providers"]["anthropic"]["api_key"], "good")
        self.assertEqual(data["providers"]["anthropic"]["model"], onboarding.providers.get("anthropic")["model"])
        self.assertEqual(data["active_provider"], "anthropic")
        self.assertTrue(os.path.isfile(config.path()))

    def test_add_another_model(self):
        self.run_flow(
            ["Alex", "deepseek", "yes", "3", "finish"],
            ["k1", "k2"],
            ["ok", "ok"],
        )
        data = config.load()
        self.assertEqual(set(data["providers"]), {"deepseek", "qwen"})

    def test_skip_everything(self):
        self.run_flow(["skip", "skip"], [], [])
        self.assertTrue(config.is_onboarded())
        self.assertEqual(config.load()["providers"], {})

    def test_skip_after_rejected_key(self):
        self.run_flow(["Sam", "groq", "skip"], ["bad", "skip"], ["rejected"])
        data = config.load()
        self.assertTrue(config.is_onboarded())
        self.assertEqual(data["providers"], {})

    def test_provider_list_marks_free(self):
        text = self.run_flow(["skip", "skip"], [], [])
        self.assertIn("Groq [Free]", text)
        self.assertIn("FreeLLMAPI [Free]", text)
        self.assertIn("FreeLLMAPI", text)
        self.assertNotIn("DeepSeek [Free]", text)
        self.assertNotIn("Anthropic [Free]", text)

    def test_freellmapi_install_needs_consent(self):
        with mock.patch.object(onboarding.freellmapi, "running", return_value=False), \
             mock.patch.object(onboarding.freellmapi, "install") as installer:
            text = self.run_flow(["skip", "freellmapi", "n", "skip"], [], [])
        installer.assert_not_called()
        self.assertIn(onboarding.freellmapi.command_text(), text)
        self.assertIn("Install skipped", text)
        self.assertEqual(config.load()["providers"], {})

    def test_freellmapi_install_with_consent(self):
        with mock.patch.object(onboarding.freellmapi, "running", return_value=False), \
             mock.patch.object(onboarding.freellmapi, "install", return_value=None) as installer:
            text = self.run_flow(["skip", "freellmapi", "y", "finish"], ["freellmapi-key"], ["ok"])
        installer.assert_called_once_with()
        data = config.load()
        self.assertEqual(
            data["providers"]["freellmapi"],
            {"name": "FreeLLMAPI", "api_key": "freellmapi-key", "model": "auto"},
        )
        self.assertEqual(data["active_provider"], "freellmapi")
        self.assertIn("FreeLLMAPI is running", text)
        self.assertIn("http://localhost:3001", text)

    def test_freellmapi_running_skips_install(self):
        with mock.patch.object(onboarding.freellmapi, "running", return_value=True), \
             mock.patch.object(onboarding.freellmapi, "install") as installer:
            text = self.run_flow(["skip", "freellmapi", "finish"], ["k"], ["ok"])
        installer.assert_not_called()
        self.assertNotIn("U-Code can run the official installer", text)
        self.assertIn("FreeLLMAPI is running", text)
        self.assertIn("freellmapi", config.load()["providers"])

    def test_freellmapi_install_failure(self):
        with mock.patch.object(onboarding.freellmapi, "running", return_value=False), \
             mock.patch.object(onboarding.freellmapi, "install", return_value="The installer stopped with exit code 1."):
            text = self.run_flow(["skip", "freellmapi", "y", "skip"], [], [])
        self.assertIn("installer failed", text)
        self.assertEqual(config.load()["providers"], {})


if __name__ == "__main__":
    unittest.main()
