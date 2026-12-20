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
from src.core.commands import session_commands
from src.core.runtime import agent, chat, tools, undo


class UndoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = tmp.name
        self.root = os.path.join(self.base, "project")
        os.makedirs(self.root)
        patcher = mock.patch.dict(os.environ, {"APPDATA": os.path.join(self.base, "appdata")})
        patcher.start()
        self.addCleanup(patcher.stop)
        old_cwd = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, old_cwd)
        undo.clear()
        self.addCleanup(undo.clear)

    def read(self, name):
        with open(os.path.join(self.root, name), encoding="utf-8") as file:
            return file.read()

    def test_write_and_new_file_restored(self):
        existing = os.path.join(self.root, "a.txt")
        with open(existing, "w", encoding="utf-8") as file:
            file.write("old")
        undo.begin(self.root)
        tools.run("write", {"path": "a.txt", "content": "new"}, self.root)
        tools.run("write", {"path": "new.txt", "content": "fresh"}, self.root)
        undo.finish()
        self.assertIn("+new", undo.diff())
        result = undo.undo()
        self.assertEqual(result["restored"], [existing])
        self.assertEqual(result["removed"], [os.path.join(self.root, "new.txt")])
        self.assertEqual(self.read("a.txt"), "old")
        self.assertFalse(os.path.exists(os.path.join(self.root, "new.txt")))
        self.assertEqual(undo.diff(), "")
        self.assertIsNone(undo.undo())

    def test_edit_twice_same_turn_restores_original(self):
        path = os.path.join(self.root, "e.txt")
        with open(path, "w", encoding="utf-8") as file:
            file.write("a\nb\n")
        undo.begin(self.root)
        tools.run("edit", {"path": "e.txt", "old": "a", "new": "A"}, self.root)
        tools.run("edit", {"path": "e.txt", "old": "b", "new": "B"}, self.root)
        undo.finish()
        self.assertEqual(self.read("e.txt"), "A\nB\n")
        undo.undo()
        self.assertEqual(self.read("e.txt"), "a\nb\n")

    def test_no_record_outside_turn(self):
        tools.run("write", {"path": "a.txt", "content": "x"}, self.root)
        self.assertIsNone(undo.undo())
        self.assertEqual(undo.diff(), "")

    def test_stack_keeps_last_ten_turns(self):
        path = os.path.join(self.root, "count.txt")
        with open(path, "w", encoding="utf-8") as file:
            file.write("v0")
        for index in range(1, 12):
            undo.begin(self.root)
            tools.run("write", {"path": "count.txt", "content": "v" + str(index)}, self.root)
            undo.finish()
        results = 0
        for _ in range(10):
            result = undo.undo()
            self.assertIsNotNone(result)
            results += 1
        self.assertEqual(results, 10)
        self.assertIsNone(undo.undo())
        self.assertEqual(self.read("count.txt"), "v1")

    def test_large_file_skipped(self):
        path = os.path.join(self.root, "big.txt")
        with open(path, "wb") as file:
            file.write(b"x" * (undo.MAX_SNAPSHOT + 1))
        undo.begin(self.root)
        tools.run("write", {"path": "big.txt", "content": "small"}, self.root)
        undo.finish()
        result = undo.undo()
        self.assertEqual(result["restored"], [])
        self.assertEqual(result["skipped"], [path])
        self.assertEqual(self.read("big.txt"), "small")

    def test_diff_shows_unified_changes(self):
        path = os.path.join(self.root, "one.txt")
        with open(path, "w", encoding="utf-8") as file:
            file.write("line one\n")
        undo.begin(self.root)
        tools.run("edit", {"path": "one.txt", "old": "one", "new": "two"}, self.root)
        tools.run("write", {"path": "added.txt", "content": "hello\n"}, self.root)
        undo.finish()
        text = undo.diff()
        self.assertIn("--- a/one.txt", text)
        self.assertIn("+++ b/one.txt", text)
        self.assertIn("-line one", text)
        self.assertIn("+line two", text)
        self.assertIn("+++ b/added.txt", text)
        self.assertIn("+hello", text)

    def test_command_outputs(self):
        self.assertIn("Nothing to undo", commands.run("/undo")[0])
        self.assertIn("bash commands are not tracked", commands.run("/undo")[-1])
        self.assertIn("No tracked changes", commands.run("/diff")[0])
        self.assertIsInstance(commands.run("/context"), commands.Context)
        undo.begin(self.root)
        tools.run("write", {"path": "c.txt", "content": "hi"}, self.root)
        undo.finish()
        lines = commands.run("/undo")
        self.assertIn("Removed 1 new file(s): c.txt", lines[0])
        self.assertIn("bash commands are not tracked", lines[-1])
        self.assertIn("No tracked changes", commands.run("/diff")[0])

    def test_undo_and_diff_survive_session_reload(self):
        existing = os.path.join(self.root, "p.txt")
        with open(existing, "w", encoding="utf-8") as file:
            file.write("old")
        undo.use("sess-1")
        undo.begin(self.root)
        tools.run("write", {"path": "p.txt", "content": "new"}, self.root)
        tools.run("write", {"path": "q.txt", "content": "fresh"}, self.root)
        undo.finish()
        stack_file = os.path.join(undo.undo_dir(), "sess-1", "stack.json")
        self.assertTrue(os.path.isfile(stack_file))
        undo.use("sess-1")
        self.assertIn("+new", undo.diff())
        result = undo.undo()
        self.assertEqual(result["restored"], [existing])
        self.assertEqual(result["removed"], [os.path.join(self.root, "q.txt")])
        self.assertEqual(self.read("p.txt"), "old")
        self.assertFalse(os.path.exists(os.path.join(self.root, "q.txt")))
        self.assertFalse(os.path.exists(os.path.join(undo.undo_dir(), "sess-1")))
        self.assertIsNone(undo.undo())

    def test_sessions_have_separate_undo_stacks(self):
        path = os.path.join(self.root, "s.txt")
        with open(path, "w", encoding="utf-8") as file:
            file.write("v0")
        undo.use("sess-a")
        undo.begin(self.root)
        tools.run("write", {"path": "s.txt", "content": "v1"}, self.root)
        undo.finish()
        undo.use("sess-b")
        self.assertIsNone(undo.undo())
        self.assertEqual(undo.diff(), "")
        undo.use("sess-a")
        self.assertIsNotNone(undo.undo())
        self.assertEqual(self.read("s.txt"), "v0")

    def test_delete_session_drops_undo(self):
        session = session_commands.create(os.getcwd())
        session_commands.save(session, [{"role": "user", "content": "task"}], cwd=os.getcwd())
        undo.use(session["id"])
        undo.begin(self.root)
        tools.run("write", {"path": "d.txt", "content": "x"}, self.root)
        undo.finish()
        folder = os.path.join(undo.undo_dir(), session["id"])
        self.assertTrue(os.path.isdir(folder))
        self.assertTrue(session_commands.delete(session["id"]))
        self.assertFalse(os.path.exists(folder))
        undo.use(session["id"])
        self.assertIsNone(undo.undo())

    def test_agent_turn_is_one_undo_group(self):
        replies = [
            '<tool name="write">{"path": "c.txt", "content": "one"}</tool>',
            '<tool name="write">{"path": "c.txt", "content": "two"}</tool>',
            "[U] Done.",
        ]
        with mock.patch.object(chat, "_candidates", return_value=[]), \
             mock.patch.object(chat, "_complete", side_effect=lambda *a, **k: replies.pop(0)), \
             mock.patch.object(agent.mcp, "catalog", return_value=""):
            agent.run("make c.txt", [], self.root)
        path = os.path.join(self.root, "c.txt")
        self.assertEqual(self.read("c.txt"), "two")
        text = undo.diff()
        self.assertIn("+two", text)
        self.assertNotIn("+one", text)
        result = undo.undo()
        self.assertEqual(result["removed"], [path])
        self.assertFalse(os.path.exists(path))


if __name__ == "__main__":
    unittest.main()
