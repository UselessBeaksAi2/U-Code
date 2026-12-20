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

from src.core.commands import session_commands


class SessionCommandsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = tmp.name
        patcher = mock.patch.dict(os.environ, {"APPDATA": self.base})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cwd_a = os.path.join(self.base, "work", "a")
        self.cwd_b = os.path.join(self.base, "work", "b")
        os.makedirs(self.cwd_a)
        os.makedirs(self.cwd_b)

    def run_cmd(self, args="", answers=(), cwd=None):
        printed = []
        answer_iter = iter(answers)

        def fake_input(prompt=""):
            printed.append(prompt)
            try:
                return next(answer_iter)
            except StopIteration:
                raise EOFError

        with mock.patch("builtins.input", side_effect=fake_input), \
             mock.patch("builtins.print", side_effect=lambda *p, **k: printed.append(" ".join(str(x) for x in p))):
            result = session_commands.run(args, cwd or self.cwd_a)
        return result, "\n".join(printed)

    def test_save_load_list_delete(self):
        session = session_commands.create(self.cwd_a)
        history = [
            {"role": "user", "content": "Fix the login bug\nmore text"},
            {"role": "assistant", "content": "[U] done"},
            "bad",
        ]
        with mock.patch.object(session_commands.time, "time", return_value=1000.0):
            session_commands.save(session, history, chat_mode=True, build_mode="plan", plan_pending=True, cwd=self.cwd_a)
        path = os.path.join(session_commands.sessions_dir(), session["id"] + ".json")
        self.assertTrue(os.path.isfile(path))
        loaded = session_commands.load(session["id"])
        self.assertEqual(loaded["title"], "Fix the login bug")
        self.assertEqual(loaded["history"], history[:2])
        self.assertTrue(loaded["chat_mode"])
        self.assertEqual(loaded["build_mode"], "plan")
        self.assertTrue(loaded["plan_pending"])
        self.assertEqual(loaded["cwd"], os.path.abspath(self.cwd_a))
        self.assertEqual([item["id"] for item in session_commands.list_sessions(self.cwd_a)], [session["id"]])
        self.assertEqual(session_commands.list_sessions(self.cwd_b), [])
        self.assertEqual(session_commands.latest(self.cwd_a)["id"], session["id"])
        self.assertIsNone(session_commands.load("missing"))
        self.assertIsNone(session_commands.load("../etc/passwd"))
        with self.assertRaises(ValueError):
            session_commands.save({"id": "../bad"}, [])
        self.assertTrue(session_commands.delete(session["id"]))
        self.assertFalse(session_commands.delete(session["id"]))
        self.assertIsNone(session_commands.load(session["id"]))

    def test_latest_orders_by_update_time(self):
        first = session_commands.create(self.cwd_a)
        second = session_commands.create(self.cwd_a)
        with mock.patch.object(session_commands.time, "time", return_value=100.0):
            session_commands.save(first, [{"role": "user", "content": "old"}], cwd=self.cwd_a)
        with mock.patch.object(session_commands.time, "time", return_value=200.0):
            session_commands.save(second, [{"role": "user", "content": "new"}], cwd=self.cwd_a)
        self.assertEqual([item["id"] for item in session_commands.list_sessions(self.cwd_a)], [second["id"], first["id"]])
        self.assertEqual(session_commands.latest(self.cwd_a)["id"], second["id"])

    def test_title_fallback_and_clip(self):
        session = session_commands.create(self.cwd_a)
        session_commands.save(session, [
            {"role": "assistant", "content": "hi"},
            {"role": "user", "content": "x" * 80},
        ], cwd=self.cwd_a)
        loaded = session_commands.load(session["id"])
        self.assertEqual(len(loaded["title"]), 60)
        self.assertTrue(loaded["title"].endswith("..."))
        other = session_commands.create(self.cwd_a)
        session_commands.save(other, [{"role": "assistant", "content": "hi"}], cwd=self.cwd_a)
        self.assertEqual(session_commands.load(other["id"])["title"], "")
        self.assertEqual(session_commands.load(other["id"])["build_mode"], "build")

    def test_title_kept_after_compaction(self):
        session = session_commands.create(self.cwd_a)
        session_commands.save(session, [{"role": "user", "content": "my task"}], cwd=self.cwd_a)
        compacted = [{"role": "user", "content": "Summary of the earlier conversation:\nstuff"}]
        session_commands.save(session, compacted, cwd=self.cwd_a)
        self.assertEqual(session_commands.load(session["id"])["title"], "my task")
        fresh = session_commands.create(self.cwd_a)
        session_commands.save(fresh, compacted, cwd=self.cwd_a)
        self.assertEqual(session_commands.load(fresh["id"])["title"], "")

    def test_delete_drops_undo(self):
        session = session_commands.create(self.cwd_a)
        session_commands.save(session, [{"role": "user", "content": "task"}], cwd=self.cwd_a)
        with mock.patch.object(session_commands.undo, "drop_session") as drop:
            self.assertTrue(session_commands.delete(session["id"]))
        drop.assert_called_once_with(session["id"])

    def test_run_open_new_and_delete(self):
        first = session_commands.create(self.cwd_a)
        session_commands.save(first, [{"role": "user", "content": "first task"}], cwd=self.cwd_a)
        action, text = self.run_cmd(answers=["1"])
        self.assertEqual(action.kind, "open")
        self.assertEqual(action.session["id"], first["id"])
        self.assertIn("first task", text)
        self.assertIn("Type a number to open", text)
        action, _ = self.run_cmd(args="new")
        self.assertEqual(action.kind, "new")
        second = session_commands.create(self.cwd_a)
        session_commands.save(second, [{"role": "user", "content": "second task"}], cwd=self.cwd_a)
        action, text = self.run_cmd(answers=["delete 1", "q"])
        self.assertIsNone(action)
        self.assertIn("Deleted session:", text)
        self.assertEqual(len(session_commands.list_sessions(self.cwd_a)), 1)
        action, text = self.run_cmd(answers=["bogus", "9", "q"])
        self.assertIsNone(action)
        self.assertIn("Unknown choice", text)
        self.assertIn("Pick a number", text)
        action, text = self.run_cmd(cwd=self.cwd_b)
        self.assertIsNone(action)
        self.assertIn("No saved sessions", text)


if __name__ == "__main__":
    unittest.main()
