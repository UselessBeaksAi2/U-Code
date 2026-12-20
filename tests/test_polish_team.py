# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import json
import os
import tempfile
import unittest
from unittest import mock

from src.core.runtime import agent, chat, polish, polishrun, undo


def write(root, files):
    for path, text in files.items():
        full = os.path.join(root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as file:
            file.write(text)


class TeamPlanTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name

    def test_website_team(self):
        write(self.root, {
            "index.html": '<!doctype html><html><head><meta name="viewport" content="width=device-width"></head>'
                          '<body><img src="x.png" alt="x"></body></html>',
            "app.js": "console.log(1);\n",
        })
        self.assertEqual(polish.project_kind(self.root), "website")
        tasks = polish.subagent_tasks(self.root, "Build a cafe site")
        self.assertEqual([item["agent"] for item in tasks], ["test", "security", "frontend"])
        for item in tasks:
            self.assertIn("Do not create, edit or delete any project file", item["task"])
            self.assertIn("Do not fix anything", item["task"])
            self.assertIn("Build a cafe site", item["task"])
            self.assertIn("real testing", item["task"])
        test_task = tasks[0]["task"]
        self.assertIn("check tool", test_task)
        self.assertIn("http.server", test_task)
        self.assertIn("127.0.0.1", test_task)
        self.assertIn("web tool", test_task)
        security_task = tasks[1]["task"]
        self.assertIn("innerHTML", security_task)
        self.assertIn("eval", security_task)
        self.assertIn("severity (high, medium, low)", security_task)
        frontend_task = tasks[2]["task"]
        self.assertIn("contrast", frontend_task)
        self.assertIn("Escape", frontend_task)

    def test_discord_bot_team(self):
        write(self.root, {
            "requirements.txt": "discord.py==2.4.0\n",
            "bot.py": "import discord\n\nclient = discord.Client(intents=discord.Intents.default())\n",
        })
        self.assertEqual(polish.project_kind(self.root), "discord_bot")
        tasks = polish.subagent_tasks(self.root, "Make a moderation bot")
        self.assertEqual([item["agent"] for item in tasks], ["test", "security", "review"])
        self.assertIn("without connecting to Discord", tasks[0]["task"])
        self.assertIn("Never print, copy or use a token", tasks[0]["task"])
        self.assertIn("py_compile", tasks[0]["task"])
        self.assertIn("hardcoded tokens", tasks[1]["task"])
        self.assertIn("permission or admin checks", tasks[1]["task"])

    def test_discord_bot_detected_from_import_without_requirements(self):
        write(self.root, {"cogs/mod.py": "from discord.ext import commands\n"})
        self.assertEqual(polish.project_kind(self.root), "discord_bot")

    def test_python_app_team(self):
        write(self.root, {"app.py": "print('hi')\n", "test_app.py": "import unittest\n"})
        self.assertEqual(polish.project_kind(self.root), "python")
        tasks = polish.subagent_tasks(self.root, "Build a todo CLI")
        self.assertEqual([item["agent"] for item in tasks], ["test", "security", "review"])
        self.assertIn("--help", tasks[0]["task"])
        self.assertIn("py_compile", tasks[0]["task"])
        self.assertIn("shell=True", tasks[1]["task"])
        self.assertIn("Build a todo CLI", tasks[1]["task"])

    def test_bot_with_docs_page_is_still_a_discord_bot(self):
        write(self.root, {
            "requirements.txt": "discord.py==2.4.0\n",
            "bot.py": "import discord\n",
            "docs/index.html": "<!doctype html><html><body>Docs</body></html>",
        })
        self.assertEqual(polish.project_kind(self.root), "discord_bot")
        self.assertEqual([item["agent"] for item in polish.subagent_tasks(self.root, "bot")], ["test", "security", "review"])

    def test_node_app_with_python_helper_is_node(self):
        write(self.root, {
            "package.json": '{"name": "demo"}\n',
            "index.js": "console.log(1);\n",
            "scripts/helper.py": "print(1)\n",
        })
        self.assertEqual(polish.project_kind(self.root), "node")
        self.assertEqual([item["agent"] for item in polish.subagent_tasks(self.root, "x")], ["test", "security", "review"])

    def test_node_app_team(self):
        write(self.root, {
            "package.json": '{"name": "demo", "scripts": {"test": "node test.js"}}\n',
            "index.js": "console.log(1);\n",
        })
        self.assertEqual(polish.project_kind(self.root), "node")
        tasks = polish.subagent_tasks(self.root, "Make a CLI")
        self.assertEqual([item["agent"] for item in tasks], ["test", "security", "review"])
        self.assertIn("npm test", tasks[0]["task"])

    def test_unknown_project_gets_test_and_security(self):
        write(self.root, {"README.md": "Hello\n"})
        self.assertEqual(polish.project_kind(self.root), "unknown")
        tasks = polish.subagent_tasks(self.root, "x")
        self.assertEqual([item["agent"] for item in tasks], ["test", "security"])
        self.assertIn("real commands", tasks[0]["task"])

    def test_long_request_is_shortened(self):
        write(self.root, {"main.py": "print(1)\n"})
        tasks = polish.subagent_tasks(self.root, "y" * 5000)
        self.assertNotIn("y" * 1300, tasks[0]["task"])
        self.assertIn("...", tasks[0]["task"])

    def test_review_prompt_includes_team_reports(self):
        text = polish.review_prompt(1, 2, "make it", True, team_reports="[test subagent]\n[U] found it")
        self.assertIn("Subagents already tested this project in real time", text)
        self.assertIn("[test subagent]\n[U] found it", text)
        self.assertNotIn("Subagents already tested", polish.review_prompt(2, 2, "make it", True))


class AgentTeamTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        env_patch = mock.patch.dict(os.environ, {"APPDATA": os.path.join(tmp.name, "appdata")})
        env_patch.start()
        self.addCleanup(env_patch.stop)
        undo.clear()
        self.addCleanup(undo.clear)
        for patcher in (
            mock.patch.object(agent.mcp, "catalog", return_value=""),
            mock.patch.object(agent.memory, "read", return_value=""),
            mock.patch.object(polishrun.screenshot, "find_browser", return_value=None),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_agent(self, replies, **kwargs):
        history = kwargs.pop("history", [])

        def fake(candidates, system, messages, on_text=None, on_thinking=None):
            return replies.pop(0)

        with mock.patch.object(chat, "_candidates", return_value=[]), \
             mock.patch.object(chat, "_complete", side_effect=fake) as complete:
            out = agent.run("make a site", history, self.root, **kwargs)
        return out, history, complete

    def test_team_runs_before_pass_one(self):
        replies = [
            '<tool name="write">{"path": "index.html", "content": "<h1>Hi</h1>"}</tool>',
            "[U] Built the site.",
            "[U] Pass 1 done.",
            "[U] Pass 2 done.",
        ]
        spawned = []

        def spawn(kind, task, root, mode="build"):
            spawned.append((kind, task))
            return "[U] " + kind + " found a broken link in index.html"

        tool_calls = []
        passes = []
        with mock.patch.object(agent, "_spawn_report", side_effect=spawn):
            out, history, complete = self.run_agent(
                replies, auto_polish=True,
                on_tool=lambda name, args: tool_calls.append((name, args.get("agent"))),
                on_polish=lambda number, total: passes.append((number, total)),
            )
        self.assertEqual(out, "[U] Pass 2 done.")
        self.assertEqual([kind for kind, _ in spawned], ["test", "security", "frontend"])
        self.assertEqual(passes, [(1, 2), (2, 2)])
        self.assertEqual(complete.call_count, 4)
        self.assertEqual([kind for name, kind in tool_calls if name == "agent"], ["test", "security", "frontend"])
        prompts = [m["content"] for m in history if m["content"].startswith("Automatic polish pass")]
        self.assertEqual(len(prompts), 2)
        self.assertIn("Subagents already tested this project in real time", prompts[0])
        self.assertIn("[test subagent]", prompts[0])
        self.assertIn("test found a broken link", prompts[0])
        self.assertIn("[security subagent]", prompts[0])
        self.assertIn("[frontend subagent]", prompts[0])
        self.assertNotIn("Subagents already tested", prompts[1])
        for kind, task in spawned:
            self.assertTrue(task.startswith("Final check of this website"), task)
            self.assertIn("make a site", task)
            self.assertIn("Do not create, edit or delete any project file", task)

    def test_team_limited_to_installed_agents(self):
        replies = [
            '<tool name="write">{"path": "index.html", "content": "<h1>Hi</h1>"}</tool>',
            "[U] Built.",
            "[U] Pass 1.",
            "[U] Pass 2.",
        ]
        spawned = []

        def spawn(kind, task, root, mode="build"):
            spawned.append(kind)
            return "[U] " + kind + " report"

        agents = {
            "test": {"when": "tests", "body": "You are a tester."},
            "security": {"when": "security", "body": "You are security."},
        }
        with mock.patch.object(agent, "load_agents", return_value=agents), \
             mock.patch.object(agent, "_spawn_report", side_effect=spawn):
            out, history, complete = self.run_agent(replies, auto_polish=True)
        self.assertEqual(spawned, ["test", "security"])
        self.assertEqual(out, "[U] Pass 2.")

    def test_subagent_error_is_included_in_prompt(self):
        replies = [
            '<tool name="write">{"path": "index.html", "content": "<h1>Hi</h1>"}</tool>',
            "[U] Built.",
            "[U] Pass 1.",
            "[U] Pass 2.",
        ]
        with mock.patch.object(agent, "_spawn_report", return_value="Error: subagent failed: HTTP 500"):
            out, history, complete = self.run_agent(replies, auto_polish=True)
        prompt = [m["content"] for m in history if m["content"].startswith("Automatic polish pass")][0]
        self.assertIn("Error: subagent failed: HTTP 500", prompt)
        self.assertIn("[test subagent]", prompt)
        self.assertEqual(out, "[U] Pass 2.")

    def test_polish_now_spawns_team(self):
        write(self.root, {"app.py": "print('hi')\n"})
        history = [
            {"role": "user", "content": "make a greeting app"},
            {"role": "assistant", "content": "[U] Built it."},
        ]
        replies = ["[U] New pass 1.", "[U] New pass 2."]
        spawned = []

        def spawn(kind, task, root, mode="build"):
            spawned.append(kind)
            return "[U] " + kind + " report"

        with mock.patch.object(agent, "_spawn_report", side_effect=spawn), \
             mock.patch.object(chat, "_candidates", return_value=[]), \
             mock.patch.object(chat, "_complete", side_effect=lambda *a, **k: replies.pop(0)):
            out = agent.polish_now(history, self.root)
        self.assertEqual(out, "[U] New pass 2.")
        self.assertEqual(spawned, ["test", "security", "review"])
        prompt = [m["content"] for m in history if m["content"].startswith("Automatic polish pass")][0]
        self.assertIn("[test subagent]", prompt)
        self.assertIn("make a greeting app", prompt)

    def test_spawn_report_runs_report_only_subagent(self):
        seen = {}

        def fake_run(user_text, history, root, **kwargs):
            seen["args"] = (user_text, history, root, kwargs)
            return "[U] done"

        with mock.patch.object(agent, "run", side_effect=fake_run):
            report = agent._spawn_report("test", "check the site", self.root, "build")
        self.assertEqual(report, "[U] done")
        text, hist, root, kwargs = seen["args"]
        self.assertEqual(text, "check the site")
        self.assertEqual(hist, [])
        self.assertEqual(root, self.root)
        self.assertEqual(kwargs["depth"], 1)
        self.assertEqual(kwargs["agent_name"], "test")
        self.assertTrue(kwargs["report_only"])
        with mock.patch.object(agent, "run", side_effect=chat.ChatError("down")):
            self.assertIn("subagent failed: down", agent._spawn_report("test", "x", self.root))
        with mock.patch.object(agent, "run", return_value=""):
            self.assertEqual(agent._spawn_report("test", "x", self.root), "(subagent returned nothing)")

    def test_spawn_report_restores_files_changed_by_subagent(self):
        write(self.root, {"keep.txt": "original\n", "notes.txt": "stay\n"})

        def fake_run(task, history, root, **kwargs):
            with open(os.path.join(root, "keep.txt"), "w", encoding="utf-8") as file:
                file.write("changed\n")
            os.remove(os.path.join(root, "notes.txt"))
            with open(os.path.join(root, "sneaky.txt"), "w", encoding="utf-8") as file:
                file.write("extra\n")
            return "[U] report"

        with mock.patch.object(agent, "run", side_effect=fake_run):
            report = agent._spawn_report("test", "x", self.root)
        self.assertIn("[U] report", report)
        self.assertIn("files changed by this subagent were put back", report)
        with open(os.path.join(self.root, "keep.txt"), encoding="utf-8") as file:
            self.assertEqual(file.read(), "original\n")
        with open(os.path.join(self.root, "notes.txt"), encoding="utf-8") as file:
            self.assertEqual(file.read(), "stay\n")
        self.assertFalse(os.path.exists(os.path.join(self.root, "sneaky.txt")))
        leftovers = [name for name in os.listdir(tempfile.gettempdir()) if name.startswith("ucode-check-")]
        self.assertEqual(leftovers, [])

    def test_report_only_prompt_and_tool_guard(self):
        write(self.root, {"note.txt": "hello\n"})
        text = agent.prompt(self.root, depth=1, agent_name="test", report_only=True)
        self.assertIn("REPORT-ONLY MODE", text)
        self.assertIn("Do not create, edit or delete any project file, including through bash", text)
        self.assertNotIn("You are a testing specialist", text)
        self.assertNotIn("Your job is to create, fix", text)
        self.assertNotIn('- write {"path"', text)
        self.assertNotIn('- edit {"path"', text)
        self.assertNotIn('- todo {"items"', text)
        self.assertNotIn('- mcp {"connector"', text)
        self.assertNotIn("Use the todo tool", text)
        self.assertNotIn("Use the mcp tool", text)
        self.assertNotIn("Read a file before you edit it", text)
        self.assertNotIn("Website and UI design", text)
        normal = agent.prompt(self.root, depth=1, agent_name="test")
        self.assertNotIn("REPORT-ONLY MODE", normal)
        self.assertIn("You are a testing specialist", normal)
        self.assertIn('- write {"path"', normal)
        self.assertIn('- edit {"path"', normal)
        self.assertIn('- mcp {"connector"', normal)
        self.assertIn("Use the todo tool", normal)
        out = agent._tool("write", {"path": "x.txt", "content": "x"}, self.root, "build", 1, agent_name="test", report_only=True)
        self.assertIn("only tests and reports", out)
        self.assertFalse(os.path.exists(os.path.join(self.root, "x.txt")))
        out = agent._tool("edit", {"path": "note.txt", "old": "hello", "new": "bye"}, self.root, "build", 1, agent_name="security", report_only=True)
        self.assertIn("only tests and reports", out)
        with open(os.path.join(self.root, "note.txt"), encoding="utf-8") as file:
            self.assertEqual(file.read(), "hello\n")
        out = agent._tool("mcp", {"connector": "Demo", "tool": "x"}, self.root, "build", 1, report_only=True)
        self.assertIn("only tests and reports", out)
        self.assertEqual(agent._tool("bash", {"command": "echo hi"}, self.root, "build", 1, agent_name="test", report_only=True), "hi")
        self.assertIn("hello", agent._tool("read", {"path": "note.txt"}, self.root, "build", 1, agent_name="test", report_only=True))
        self.assertIn("note.txt", agent._tool("glob", {"pattern": "*.txt"}, self.root, "build", 1, agent_name="test", report_only=True))

    def test_take_shots_includes_height_for_gallery(self):
        shot = os.path.join(self.root, "shot-320.png")
        with open(shot, "wb") as file:
            file.write(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
        info = {"folder": self.root, "url": "http://127.0.0.1:4321/"}
        with mock.patch.object(polishrun.screenshot, "find_browser", return_value="edge"), \
             mock.patch.object(polishrun.preview, "find_site", return_value=info), \
             mock.patch.object(polishrun.preview, "start", return_value=info), \
             mock.patch.object(polishrun.preview, "url", return_value=None), \
             mock.patch.object(polishrun.preview, "stop") as stop, \
             mock.patch.object(polishrun.screenshot, "capture",
                               return_value={"shots": [{"width": 320, "height": 568, "path": shot}], "error": ""}):
            shots, state, gallery = polishrun.take_shots(self.root)
        self.assertEqual(state, "attached")
        self.assertEqual(shots[0]["height"], 568)
        self.assertEqual(gallery, os.path.join(self.root, "gallery.html"))
        self.assertTrue(os.path.isfile(gallery))
        stop.assert_called_once()
        with open(gallery, encoding="utf-8") as file:
            self.assertIn("320 x 568 pixels", file.read())

    def test_report_only_run_skips_mcp_catalog(self):
        write(self.root, {"app.py": "print(1)\n"})
        systems = []

        def fake(candidates, system, messages, on_text=None, on_thinking=None):
            systems.append(system)
            return "[U] done"

        with mock.patch.object(agent.mcp, "catalog", return_value="Demo connector"), \
             mock.patch.object(chat, "_candidates", return_value=[]), \
             mock.patch.object(chat, "_complete", side_effect=fake):
            agent.run("check", [], self.root, depth=1, agent_name="test", report_only=True)
            agent.run("normal", [], self.root, depth=1, agent_name="test")
        self.assertNotIn("Demo connector", systems[0])
        self.assertNotIn("MCP connectors", systems[0])
        self.assertIn("Demo connector", systems[1])

    def scripted_run(self, root, user_text, main_responder, subagent_responder):
        seen = []
        calls = {"main": 0}

        def fake(candidates, system, messages, on_text=None, on_thinking=None):
            if "REPORT-ONLY MODE" in system:
                first = messages[0]["content"]
                if "security review" in first:
                    kind = "security"
                elif "review the UI code" in first:
                    kind = "frontend"
                elif "test the " in first:
                    kind = "test"
                else:
                    kind = "review"
                calls[kind] = calls.get(kind, 0) + 1
                seen.append({"kind": kind, "system": system, "messages": [dict(m) for m in messages], "n": calls[kind]})
                return subagent_responder(kind, calls[kind], messages)
            calls["main"] += 1
            seen.append({"kind": "main", "system": system, "messages": [dict(m) for m in messages], "n": calls["main"]})
            return main_responder(calls["main"], messages)

        with mock.patch.object(chat, "_candidates", return_value=[]), \
             mock.patch.object(chat, "_complete", side_effect=fake):
            history = []
            out = agent.run(user_text, history, root, auto_polish=True)
        return out, history, seen, calls

    def main_responder(self, writes):
        def respond(number, messages):
            last = messages[-1]["content"]
            if number == 1:
                return writes
            if isinstance(last, str) and last.startswith("<tool_result"):
                return "[U] Built."
            if isinstance(last, str) and last.startswith("Automatic polish pass"):
                return "[U] Pass 1 fixed what the testers found." if "pass 1 of 2" in last else "[U] Pass 2 is done."
            return "[U] Done."
        return respond

    def polish_prompts(self, history):
        return [
            item["content"] for item in history
            if isinstance(item["content"], str) and item["content"].startswith("Automatic polish pass")
        ]

    def test_website_flow_runs_subagents_and_blocks_edits(self):
        def subagent(kind, number, messages):
            if number == 1:
                calls = ('<tool name="write">{"path": "subagent-changed.txt", "content": "bad"}</tool>\n'
                         '<tool name="bash">{"command": "echo real-tool-output"}</tool>')
                if kind == "test":
                    calls += '\n<tool name="bash">{"command": "echo bad > sneaky.txt"}</tool>'
                return calls
            return "[U] " + kind + " report: real finding"

        writes = '<tool name="write">{"path": "index.html", "content": "<h1>Hi</h1>"}</tool>'
        out, history, seen, calls = self.scripted_run(self.root, "make a site", self.main_responder(writes), subagent)
        self.assertEqual(out, "[U] Pass 2 is done.")
        self.assertEqual(calls, {"main": 4, "test": 2, "security": 2, "frontend": 2})
        self.assertFalse(os.path.exists(os.path.join(self.root, "subagent-changed.txt")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "sneaky.txt")))
        sub_seen = [item for item in seen if item["kind"] != "main"]
        self.assertEqual([item["kind"] for item in sub_seen if item["n"] == 1], ["test", "security", "frontend"])
        for item in sub_seen:
            self.assertIn("REPORT-ONLY MODE", item["system"])
            self.assertIn("Do not create, edit or delete any project file", item["system"])
            if item["n"] == 2:
                result = item["messages"][-1]["content"]
                self.assertIn("only tests and reports", result)
                self.assertIn("real-tool-output", result)
        prompts = self.polish_prompts(history)
        self.assertIn("[test subagent]\n[U] test report: real finding", prompts[0])
        self.assertIn("[security subagent]\n[U] security report: real finding", prompts[0])
        self.assertIn("[frontend subagent]\n[U] frontend report: real finding", prompts[0])
        self.assertEqual(prompts[0].count("files changed by this subagent were put back"), 1)
        self.assertIn("Subagents already tested this project in real time", prompts[0])
        self.assertNotIn("Subagents already tested", prompts[1])
        self.assertIn("make a site", prompts[0])

    def test_python_app_flow_runs_real_commands(self):
        app = (
            "import sys\n\n"
            "def greet(name):\n"
            "    return 'Hello, ' + name\n\n"
            "def main(argv=None):\n"
            "    args = list(sys.argv[1:] if argv is None else argv)\n"
            "    if '--help' in args:\n"
            "        print('Usage: app.py <name>')\n"
            "        return 0\n"
            "    print(greet(args[0] if args else 'world'))\n"
            "    return 0\n\n"
            "if __name__ == '__main__':\n"
            "    raise SystemExit(main())\n"
        )
        test = (
            "import unittest\n"
            "from app import greet\n\n"
            "class GreetTest(unittest.TestCase):\n"
            "    def test_greet(self):\n"
            "        self.assertEqual(greet('Ada'), 'Hello, Ada')\n\n"
            "if __name__ == '__main__':\n"
            "    unittest.main()\n"
        )
        writes = (
            '<tool name="write">' + json.dumps({"path": "app.py", "content": app}) + '</tool>\n'
            '<tool name="write">' + json.dumps({"path": "test_app.py", "content": test}) + '</tool>'
        )

        def subagent(kind, number, messages):
            if kind == "test":
                if number == 1:
                    return ('<tool name="bash">{"command": "python -m unittest -q"}</tool>\n'
                            '<tool name="bash">{"command": "python app.py --help"}</tool>')
                return "[U] test report: unittest passed and --help works"
            if kind == "security":
                if number == 1:
                    return '<tool name="grep">{"pattern": "eval|exec|shell", "glob": "*.py"}</tool>'
                return "[U] security report: no risky calls found"
            return "[U] review report: code looks correct"

        out, history, seen, calls = self.scripted_run(self.root, "Build a greeting CLI", self.main_responder(writes), subagent)
        self.assertEqual(out, "[U] Pass 2 is done.")
        self.assertEqual(calls, {"main": 4, "test": 2, "security": 2, "review": 1})
        test_second = [item for item in seen if item["kind"] == "test" and item["n"] == 2][0]
        results = test_second["messages"][-1]["content"]
        self.assertIn("OK", results)
        self.assertIn("Usage: app.py <name>", results)
        security_second = [item for item in seen if item["kind"] == "security" and item["n"] == 2][0]
        self.assertIn("(no matches)", security_second["messages"][-1]["content"])
        prompts = self.polish_prompts(history)
        self.assertIn("[test subagent]\n[U] test report: unittest passed and --help works", prompts[0])
        self.assertIn("[security subagent]\n[U] security report: no risky calls found", prompts[0])
        self.assertIn("[review subagent]\n[U] review report: code looks correct", prompts[0])
        self.assertIn("Build a greeting CLI", prompts[0])
        test_first = [item for item in seen if item["kind"] == "test" and item["n"] == 1][0]
        self.assertTrue(test_first["messages"][0]["content"].startswith("Final check of this Python app"))

    def test_discord_bot_flow_runs_real_checks(self):
        helpers = (
            "def is_admin(member):\n"
            "    return bool(member and getattr(member, 'administrator', False))\n"
        )
        test = (
            "import unittest\n"
            "from helpers import is_admin\n\n"
            "class AdminTest(unittest.TestCase):\n"
            "    def test_admin(self):\n"
            "        class Member:\n"
            "            administrator = True\n"
            "        self.assertTrue(is_admin(Member()))\n"
            "        self.assertFalse(is_admin(None))\n\n"
            "if __name__ == '__main__':\n"
            "    unittest.main()\n"
        )
        bot = "import os\nimport discord\n\nTOKEN = 'FAKE_TOKEN_FOR_TEST_ONLY'\n"
        writes = (
            '<tool name="write">' + json.dumps({"path": "requirements.txt", "content": "discord.py==2.4.0\n"}) + '</tool>\n'
            '<tool name="write">' + json.dumps({"path": "helpers.py", "content": helpers}) + '</tool>\n'
            '<tool name="write">' + json.dumps({"path": "test_helpers.py", "content": test}) + '</tool>\n'
            '<tool name="write">' + json.dumps({"path": "bot.py", "content": bot}) + '</tool>'
        )

        def subagent(kind, number, messages):
            if kind == "test":
                if number == 1:
                    return ('<tool name="bash">{"command": "python -m py_compile bot.py helpers.py"}</tool>\n'
                            '<tool name="bash">{"command": "python -m unittest -q test_helpers.py"}</tool>')
                return "[U] test report: compile and helper tests pass"
            if kind == "security":
                if number == 1:
                    return '<tool name="grep">{"pattern": "TOKEN\\\\s*=", "glob": "*.py"}</tool>'
                return "[U] security report: hardcoded token in bot.py"
            return "[U] review report: no blocking bugs"

        out, history, seen, calls = self.scripted_run(self.root, "Build a Discord moderation bot", self.main_responder(writes), subagent)
        self.assertEqual(out, "[U] Pass 2 is done.")
        self.assertEqual(calls, {"main": 4, "test": 2, "security": 2, "review": 1})
        test_second = [item for item in seen if item["kind"] == "test" and item["n"] == 2][0]
        results = test_second["messages"][-1]["content"]
        self.assertIn("OK", results)
        self.assertNotIn("exit code", results)
        security_second = [item for item in seen if item["kind"] == "security" and item["n"] == 2][0]
        grep_result = security_second["messages"][-1]["content"]
        self.assertIn("bot.py:4:TOKEN = 'FAKE_TOKEN_FOR_TEST_ONLY'", grep_result)
        prompts = self.polish_prompts(history)
        self.assertIn("[test subagent]\n[U] test report: compile and helper tests pass", prompts[0])
        self.assertIn("[security subagent]\n[U] security report: hardcoded token in bot.py", prompts[0])
        self.assertIn("[review subagent]\n[U] review report: no blocking bugs", prompts[0])
        self.assertIn("Build a Discord moderation bot", prompts[0])
        test_first = [item for item in seen if item["kind"] == "test" and item["n"] == 1][0]
        self.assertTrue(test_first["messages"][0]["content"].startswith("Final check of this Discord bot"))


if __name__ == "__main__":
    unittest.main()
