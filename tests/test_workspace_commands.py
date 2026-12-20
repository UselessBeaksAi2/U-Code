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

from src.core.app import config, memory
from src.core.commands import init_commands, memory_commands
from src.core.runtime import chat


def plain(text):
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


class MemoryCommandsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"APPDATA": tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_memory(self, args):
        printed = []
        with mock.patch("builtins.print", side_effect=lambda *parts, **k: printed.append(" ".join(str(p) for p in parts))):
            memory_commands.run(args)
        return plain("\n".join(printed))

    def test_empty(self):
        text = self.run_memory("")
        self.assertIn("No memory notes yet.", text)

    def test_add_and_show(self):
        text = self.run_memory("add Prefer   small diffs")
        self.assertIn("Saved to memory: - Prefer small diffs", text)
        self.run_memory("add Run tests first")
        again = self.run_memory("show")
        self.assertIn("- Prefer small diffs", again)
        self.assertIn("- Run tests first", again)
        self.assertEqual(memory.read(), "- Prefer small diffs\n- Run tests first")
        self.assertTrue(memory.memory_path().endswith(os.path.join("U-Code", "memory.md")))

    def test_bad_usage(self):
        self.assertIn("Usage: /memory", self.run_memory("nope"))
        self.assertIn("Usage: /memory add", self.run_memory("add   "))


class InitCommandsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = tmp.name
        self.project = os.path.join(self.base, "proj")
        os.makedirs(os.path.join(self.project, ".ucode"))
        with open(os.path.join(self.project, ".ucode", "project.json"), "w", encoding="utf-8") as file:
            file.write('{"id": "p1", "name": "Demo"}')
        with open(os.path.join(self.project, "main.py"), "w", encoding="utf-8") as file:
            file.write("print('hi')\n")
        with open(os.path.join(self.project, "README.md"), "w", encoding="utf-8") as file:
            file.write("# Demo\nRun: python main.py\n")

    def run_init(self, start, reply="# Demo\nUse python main.py.\n", error=None):
        printed = []
        kwargs = {"side_effect": error} if error else {"return_value": reply}
        with mock.patch.object(init_commands.projects, "current", return_value=(self.project, {"name": "Demo"}) if start else None), \
             mock.patch.object(init_commands.chat, "_candidates", return_value=[]), \
             mock.patch.object(init_commands.chat, "_complete", **kwargs) as complete, \
             mock.patch("builtins.print", side_effect=lambda *parts, **k: printed.append(" ".join(str(p) for p in parts))):
            init_commands.run("", start=start)
        return plain("\n".join(printed)), complete

    def test_writes_ucode_md(self):
        text, complete = self.run_init(self.project, reply="```markdown\n# Demo\nUse python main.py.\n```")
        self.assertIn("Wrote", text)
        target = os.path.join(self.project, "UCODE.md")
        with open(target, encoding="utf-8") as file:
            content = file.read()
        self.assertEqual(content, "# Demo\nUse python main.py.\n")
        prompt = complete.call_args[0][2][0]["content"]
        self.assertIn("main.py", prompt)
        self.assertIn("README.md", prompt)
        self.assertIn("python main.py", prompt)

    def test_existing_file_kept(self):
        with open(os.path.join(self.project, "UCODE.md"), "w", encoding="utf-8") as file:
            file.write("old")
        text, complete = self.run_init(self.project)
        self.assertIn("already exists", text)
        complete.assert_not_called()
        with open(os.path.join(self.project, "UCODE.md"), encoding="utf-8") as file:
            self.assertEqual(file.read(), "old")

    def test_no_project(self):
        text, complete = self.run_init(None)
        self.assertIn("No project here", text)
        complete.assert_not_called()

    def test_model_failure(self):
        text, complete = self.run_init(self.project, error=chat.ChatError("down"))
        self.assertIn("Init failed: down", text)
        self.assertFalse(os.path.exists(os.path.join(self.project, "UCODE.md")))

    def test_empty_reply(self):
        text, complete = self.run_init(self.project, reply="   ")
        self.assertIn("empty file", text)


if __name__ == "__main__":
    unittest.main()
