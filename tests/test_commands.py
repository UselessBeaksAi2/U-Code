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

from src.core import commands


class CommandsTest(unittest.TestCase):
    def test_clear_aliases(self):
        for line in ("/clear", "/reset", "/new", "clear"):
            self.assertIs(commands.run(line, "1.0.0"), commands.CLEAR)

    def test_exit_aliases(self):
        for line in ("/exit", "/quit"):
            self.assertIs(commands.run(line, "1.0.0"), commands.EXIT)

    def test_cd_moves_working_directory(self):
        old = os.getcwd()
        self.addCleanup(os.chdir, old)
        with tempfile.TemporaryDirectory() as tmp:
            try:
                out = commands.run("/cd " + tmp)
                self.assertEqual(out, [os.path.realpath(tmp)])
                self.assertEqual(os.path.realpath(os.getcwd()), os.path.realpath(tmp))
            finally:
                os.chdir(old)

    def test_cd_needs_path(self):
        self.assertEqual(commands.run("/cd"), ["Usage: /cd <path>"])

    def test_cd_bad_path(self):
        out = commands.run("/cd definitely-not-here-xyz")
        self.assertIn("definitely-not-here-xyz", out[0])

    def test_discord_opens_page(self):
        with mock.patch.object(commands.webbrowser, "open", return_value=True) as open_page:
            out = commands.run("/discord")
        open_page.assert_called_once_with("https://useless.best/discord")
        self.assertEqual(out, ["Opening https://useless.best/discord"])

    def test_help_lists_commands(self):
        text = "\n".join(commands.run("/help"))
        for name in ("/clear", "/exit", "/cd", "/discord"):
            self.assertIn(name, text)

    def test_version(self):
        self.assertEqual(commands.run("/version", "1.0.0"), ["Version: 1.0.0"])

    def test_onboarding(self):
        self.assertIs(commands.run("/onboarding"), commands.ONBOARD)
        self.assertIn("/onboarding", "\n".join(commands.run("/help")))

    def test_new_commands(self):
        self.assertIs(commands.run("/chat"), commands.CHAT)
        compact = commands.run("/compact focus on the API")
        self.assertIsInstance(compact, commands.Compact)
        self.assertEqual(compact.args, "focus on the API")
        with mock.patch.object(commands.provider_commands, "run") as providers_run, \
             mock.patch.object(commands.model_commands, "run") as models_run:
            self.assertIs(commands.run("/providers installed"), commands.DONE)
            self.assertIs(commands.run("/models info"), commands.DONE)
        providers_run.assert_called_once_with("installed")
        models_run.assert_called_once_with("info")
        self.assertIn("/create", "\n".join(commands.run("/help")))
        self.assertIn("built executable", commands.run("/uninstall")[0])
        self.assertIn("Usage: /create", commands.run("/create")[0])

    def test_buildmode(self):
        out = commands.run("/buildmode plan")
        self.assertIsInstance(out, commands.BuildMode)
        self.assertEqual(out.args, "plan")
        self.assertIn("/buildmode", "\n".join(commands.run("/help")))

    def test_theme_command(self):
        with mock.patch.object(commands.theme_commands, "run") as theme_run:
            self.assertIs(commands.run("/theme ocean"), commands.DONE)
        theme_run.assert_called_once_with("ocean")
        self.assertIn("/theme", "\n".join(commands.run("/help")))

    def test_connectors_command(self):
        with mock.patch.object(commands.connector_commands, "run") as connectors_run:
            self.assertIs(commands.run("/connectors custom"), commands.DONE)
        connectors_run.assert_called_once_with("custom")
        self.assertIn("/connectors", "\n".join(commands.run("/help")))

    def test_skills_command(self):
        with mock.patch.object(commands.skill_commands, "run") as skills_run:
            self.assertIs(commands.run("/skills search react"), commands.DONE)
        skills_run.assert_called_once_with("search react")
        self.assertIn("/skills", "\n".join(commands.run("/help")))

    def test_local_command(self):
        with mock.patch.object(commands.local_commands, "run") as local_run:
            self.assertIs(commands.run("/local qwen"), commands.DONE)
        local_run.assert_called_once_with("qwen")
        self.assertIn("/local", "\n".join(commands.run("/help")))

    def test_phase_one_commands(self):
        with mock.patch.object(commands.init_commands, "run") as init_run, \
             mock.patch.object(commands.memory_commands, "run") as memory_run, \
             mock.patch.object(commands.tools, "jobs_report", return_value=["No background jobs."]):
            self.assertIs(commands.run("/init"), commands.DONE)
            self.assertIs(commands.run("/memory add hi"), commands.DONE)
            self.assertEqual(commands.run("/jobs"), ["No background jobs."])
        init_run.assert_called_once_with("")
        memory_run.assert_called_once_with("add hi")
        with mock.patch.object(commands.tools, "run", return_value="Stopped job 2.") as tool_run:
            self.assertEqual(commands.run("/jobs kill 2"), ["Stopped job 2."])
        tool_run.assert_called_once_with("kill", {"id": "2"}, os.getcwd())
        help_text = "\n".join(commands.run("/help"))
        for name in ("/init", "/memory", "/jobs"):
            self.assertIn(name, help_text)

    def test_session_undo_diff_context_commands(self):
        with mock.patch.object(commands.session_commands, "run", return_value="sentinel") as sessions_run:
            self.assertEqual(commands.run("/sessions new"), "sentinel")
        sessions_run.assert_called_once_with("new", os.getcwd())
        self.assertIsInstance(commands.run("/context"), commands.Context)
        self.assertIn("Nothing to undo", commands.run("/undo")[0])
        self.assertIn("No tracked changes", commands.run("/diff")[0])
        help_text = "\n".join(commands.run("/help"))
        for name in ("/sessions", "/undo", "/diff", "/context"):
            self.assertIn(name, help_text)

    def test_is_go(self):
        self.assertTrue(commands.is_go("go"))
        self.assertTrue(commands.is_go("Go!"))
        self.assertTrue(commands.is_go("yes go"))
        self.assertFalse(commands.is_go("make the header blue"))

    def test_unknown(self):
        out = commands.run("nope", "1.0.0")
        self.assertIn("Unknown command", out[0])


if __name__ == "__main__":
    unittest.main()
