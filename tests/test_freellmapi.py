# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import subprocess
import unittest
import urllib.error
from unittest import mock

from src.core.providers import freellmapi


class FreeLLMAPITest(unittest.TestCase):
    def test_running_checks_ping(self):
        with mock.patch.object(freellmapi.urllib.request, "urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.status = 200
            self.assertTrue(freellmapi.running())
        self.assertEqual(urlopen.call_args[0][0], "http://127.0.0.1:3001/api/ping")
        errors = (
            urllib.error.URLError("down"),
            urllib.error.HTTPError("http://x", 503, "no", {}, None),
            OSError("down"),
        )
        for err in errors:
            with mock.patch.object(freellmapi.urllib.request, "urlopen", side_effect=err):
                self.assertFalse(freellmapi.running())

    def test_command_per_system(self):
        with mock.patch.object(freellmapi.os, "name", "nt"):
            self.assertEqual(freellmapi.command_text(), "iwr -useb https://freellmapi.co/install.ps1 | iex")
            self.assertEqual(freellmapi.command()[0], "powershell")
            self.assertEqual(freellmapi.command()[-1], freellmapi.command_text())
        with mock.patch.object(freellmapi.os, "name", "posix"):
            self.assertEqual(freellmapi.command_text(), "curl -fsSL https://freellmapi.co/install.sh | bash")
            self.assertEqual(freellmapi.command()[:2], ["bash", "-c"])

    def test_install_result(self):
        done = mock.Mock(returncode=0)
        with mock.patch.object(freellmapi.subprocess, "run", return_value=done) as run:
            self.assertIsNone(freellmapi.install(30))
        self.assertEqual(run.call_args[0][0], freellmapi.command())
        self.assertEqual(run.call_args[1]["timeout"], 30)
        done.returncode = 2
        with mock.patch.object(freellmapi.subprocess, "run", return_value=done):
            self.assertIn("exit code 2", freellmapi.install(30))
        with mock.patch.object(freellmapi.subprocess, "run", side_effect=subprocess.TimeoutExpired("x", 30)):
            self.assertIn("too long", freellmapi.install(30))
        with mock.patch.object(freellmapi.subprocess, "run", side_effect=OSError("no shell")):
            self.assertIn("no shell", freellmapi.install(30))


if __name__ == "__main__":
    unittest.main()
