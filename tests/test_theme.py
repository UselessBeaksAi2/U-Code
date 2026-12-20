# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import os
import re
import tempfile
import unittest
from unittest import mock

from src.core.app import config
from src.core.commands import theme_commands
from src.ui import theme


class ThemeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"APPDATA": tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(theme.use, theme.DEFAULT)

    def run_theme(self, args):
        with mock.patch("builtins.print") as printed:
            theme_commands.run(args)
        text = "\n".join(str(call.args[0]) for call in printed.call_args_list if call.args)
        return re.sub(r"\x1b\[[0-9;]*m", "", text)

    def test_lists_themes(self):
        text = self.run_theme("")
        for name in theme.names():
            self.assertIn(name, text)
        self.assertIn("* white", text)

    def test_set_theme_saves_and_applies(self):
        text = self.run_theme("ocean")
        self.assertIn("Theme set to", text)
        self.assertEqual(config.load()["theme"], "ocean")
        self.assertEqual(theme.WHITE, "\033[38;2;125;211;252m")

    def test_unknown_theme(self):
        text = self.run_theme("neon")
        self.assertIn("Unknown theme", text)
        self.assertNotIn("theme", config.load())

    def test_unknown_saved_theme_uses_default(self):
        config.save({"theme": "gone"})
        text = self.run_theme("")
        self.assertIn("* white", text)

    def test_use_unknown_falls_back(self):
        theme.use("ocean")
        theme.use("missing")
        self.assertEqual(theme.WHITE, theme._color(theme.THEMES[theme.DEFAULT]["accent"]))


if __name__ == "__main__":
    unittest.main()
