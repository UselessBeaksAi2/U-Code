# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import copy
import os
import re
import tempfile
import unittest
from unittest import mock

from src.core import commands
from src.core.app import config
from src.core.commands import polish_commands
from src.core.runtime import agent, chat, polish, polishrun, screenshot, undo


def strip_ansi(text):
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


class PolishSettingsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"APPDATA": tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_default_on_and_toggle(self):
        self.assertTrue(polish.is_enabled())
        self.assertNotIn("polish", config.load())
        polish.set_enabled(False)
        self.assertFalse(polish.is_enabled())
        self.assertIs(config.load()["polish"], False)
        polish.set_enabled(True)
        self.assertTrue(polish.is_enabled())
        self.assertIs(config.load()["polish"], True)

    def test_passes_setting(self):
        self.assertEqual(polish.passes(), 2)
        polish.set_passes(3)
        self.assertEqual(polish.passes(), 3)
        self.assertEqual(config.load()["polish_passes"], 3)
        for bad in (0, 6, -1, "x"):
            with self.assertRaises(ValueError):
                polish.set_passes(bad)
        self.assertEqual(polish.passes(), 3)
        config.save({"polish_passes": 99})
        self.assertEqual(polish.passes(), 2)
        config.save({"polish_passes": "abc"})
        self.assertEqual(polish.passes(), 2)
        config.save({"polish_passes": 5})
        self.assertEqual(polish.passes(), 5)

    def test_has_website(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertFalse(polish.has_website(root))
            os.makedirs(os.path.join(root, "src"))
            with open(os.path.join(root, "src", "app.py"), "w", encoding="utf-8") as file:
                file.write("print('hi')\n")
            self.assertFalse(polish.has_website(root))
            os.makedirs(os.path.join(root, "node_modules", "pkg"))
            with open(os.path.join(root, "node_modules", "pkg", "index.html"), "w", encoding="utf-8") as file:
                file.write("<p>x</p>")
            self.assertFalse(polish.has_website(root))
            os.makedirs(os.path.join(root, "public"))
            with open(os.path.join(root, "public", "index.html"), "w", encoding="utf-8") as file:
                file.write("<p>x</p>")
            self.assertTrue(polish.has_website(root))

    def test_has_website_ui_extensions(self):
        for name in ("App.jsx", "App.tsx", "App.vue", "App.svelte", "page.astro"):
            with tempfile.TemporaryDirectory() as root:
                os.makedirs(os.path.join(root, "src"))
                with open(os.path.join(root, "src", name), "w", encoding="utf-8") as file:
                    file.write("export default function App() { return null }\n")
                self.assertTrue(polish.has_website(root), name)

    def test_has_website_depth_limit(self):
        with tempfile.TemporaryDirectory() as root:
            deep = os.path.join(root, "a", "b", "c")
            os.makedirs(deep)
            with open(os.path.join(deep, "page.html"), "w", encoding="utf-8") as file:
                file.write("<p>deep</p>")
            self.assertFalse(polish.has_website(root))
            with open(os.path.join(root, "a", "b", "page.html"), "w", encoding="utf-8") as file:
                file.write("<p>ok</p>")
            self.assertTrue(polish.has_website(root))

    def test_website_review_prompt(self):
        first = polish.review_prompt(1, 2, "Make a cafe site", True)
        self.assertIn("Automatic polish pass 1 of 2", first)
        self.assertIn("Make a cafe site", first)
        self.assertIn("Do not ask the user anything", first)
        self.assertIn("use the check tool", first.lower())
        self.assertIn("no way to see the rendered page", first)
        self.assertIn("do not claim that you viewed it", first)
        self.assertIn("Do not claim tests you did not run", first)
        self.assertIn("CSS handles 320, 768 and 1280", first)
        self.assertIn("python -m http.server", first)
        self.assertIn("127.0.0.1", first)
        self.assertIn("Stop the server", first)
        self.assertIn("4.5:1", first)
        self.assertIn("End with a short report", first)
        self.assertIn("Run the check tool again", first)
        self.assertNotIn("Built-in site check result:", first)
        self.assertNotIn("This is the last pass", first)
        second = polish.review_prompt(2, 2, "Make a cafe site", True)
        self.assertIn("pass 2 of 2", second)
        self.assertIn("fresh eyes", second)
        self.assertIn("This is the last pass", second)
        self.assertIn("Make the result as good as it can be", second)

    def test_review_prompt_single_pass_is_the_last_pass(self):
        text = polish.review_prompt(1, 1, "Make a site", True)
        self.assertIn("pass 1 of 1", text)
        self.assertIn("This is the last pass", text)

    def test_review_prompt_with_check_and_screenshots(self):
        text = polish.review_prompt(
            1, 2, "Make a site", True,
            check_text="Site check found 1 problem(s) in 1 page(s):\n- index.html:4: <img> has no alt attribute",
        )
        self.assertIn("Built-in site check result:", text)
        self.assertIn("index.html:4: <img> has no alt attribute", text)
        attached = polish.review_prompt(1, 2, "Make a site", True, shot_state="attached")
        self.assertIn("Screenshots of the page at 320, 768 and 1280 pixels wide are attached", attached)
        saved = polish.review_prompt(
            1, 2, "Make a site", True, shot_state="saved",
            shot_paths=["/tmp/shot-320.png"], gallery="/tmp/gallery.html",
        )
        self.assertIn("not attached to this message", saved)
        self.assertIn("Do not claim that you saw them", saved)
        self.assertIn("/tmp/shot-320.png", saved)
        self.assertIn("/tmp/gallery.html", saved)
        self.assertIn("no Chrome or Edge browser", polish.review_prompt(1, 2, "x", True, shot_state="no_browser"))
        self.assertIn("no HTML page to screenshot", polish.review_prompt(1, 2, "x", True, shot_state="no_pages"))
        self.assertIn("browser failed", polish.review_prompt(1, 2, "x", True, shot_state="failed"))

    def test_code_review_prompt(self):
        text = polish.review_prompt(1, 2, "Add caching to the API", False)
        self.assertIn("Add caching to the API", text)
        self.assertIn("Run the tests, build, type check or linter", text)
        self.assertIn("Run the tests again", text)
        self.assertNotIn("check tool", text)
        self.assertIn("Edge cases and failure paths", text)
        self.assertNotIn("http.server", text)
        self.assertNotIn("lorem ipsum", text)

    def test_long_request_is_shortened(self):
        text = polish.review_prompt(1, 2, "x" * 5000, False)
        self.assertNotIn("x" * 1300, text)
        self.assertIn("...", text)
        self.assertIn("(see the conversation above)", polish.review_prompt(1, 2, "", False))


class PolishCommandTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"APPDATA": tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_cmd(self, args):
        with mock.patch("builtins.print") as printed:
            polish_commands.run(args)
        text = "\n".join(str(call.args[0]) for call in printed.call_args_list if call.args)
        return strip_ansi(text)

    def test_show_default(self):
        text = self.run_cmd("")
        self.assertIn("Polish passes after a build: on (2 passes)", text)
        self.assertIn("/polish off", text)
        self.assertIn("/polish passes 1-5", text)
        self.assertIn("/polish now", text)

    def test_off_and_on(self):
        text = self.run_cmd("off")
        self.assertIn("Polish passes: off", text)
        self.assertIs(config.load()["polish"], False)
        self.assertIn("Polish passes after a build: off", self.run_cmd(""))
        text = self.run_cmd("on")
        self.assertIn("Polish passes: on", text)
        self.assertIs(config.load()["polish"], True)

    def test_passes_option(self):
        text = self.run_cmd("passes 3")
        self.assertIn("Polish passes per build: 3", text)
        self.assertEqual(config.load()["polish_passes"], 3)
        self.assertIn("Polish passes after a build: on (3 passes)", self.run_cmd(""))
        self.assertIn("Usage: /polish [on|off|passes 1-5|now]", self.run_cmd("passes 9"))
        self.assertEqual(polish.passes(), 3)
        self.assertIn("Usage: /polish [on|off|passes 1-5|now]", self.run_cmd("passes two"))
        self.assertEqual(polish.passes(), 3)
        self.assertIn("Usage: /polish [on|off|passes 1-5|now]", self.run_cmd("passes"))
        self.assertIn("Polish passes per build: 1", self.run_cmd("passes 1"))
        self.assertIn("(1 pass)", self.run_cmd(""))

    def test_bad_option(self):
        text = self.run_cmd("maybe")
        self.assertIn("Usage: /polish [on|off|passes 1-5|now]", text)
        self.assertNotIn("polish", config.load())

    def test_now_command(self):
        with mock.patch.object(commands.polish_commands, "run") as polish_run:
            self.assertIs(commands.run("/polish now"), commands.POLISH_NOW)
            self.assertIs(commands.run("/polish on"), commands.DONE)
        polish_run.assert_called_once_with("on")

    def test_command_registered(self):
        with mock.patch.object(commands.polish_commands, "run") as polish_run:
            self.assertIs(commands.run("/polish off"), commands.DONE)
        polish_run.assert_called_once_with("off")
        help_text = "\n".join(commands.run("/help"))
        self.assertIn("/polish", help_text)
        self.assertIn("passes N", help_text)
        self.assertIn("now", help_text)


class AgentPolishTest(unittest.TestCase):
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
            mock.patch.object(agent, "_spawn_report", return_value="[U] Subagent report."),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_agent(self, replies, user_text="make a site", **kwargs):
        history = kwargs.pop("history", [])
        seen = []

        def fake(candidates, system, messages, on_text=None, on_thinking=None):
            seen.append(list(messages))
            item = replies.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

        with mock.patch.object(chat, "_candidates", return_value=[]), \
             mock.patch.object(chat, "_complete", side_effect=fake) as complete:
            out = agent.run(user_text, history, self.root, **kwargs)
        return out, history, seen, complete

    def make_shot(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "shot-320.png")
        with open(path, "wb") as file:
            file.write(screenshot.PNG_MAGIC + b"fake-image-data")
        return path

    def shot_patches(self, shot_path, site=None):
        info = site or {"url": "http://127.0.0.1:9999/", "folder": self.root, "page": "index.html"}
        capture = mock.Mock(return_value={"shots": [{"width": 320, "height": 568, "path": shot_path}], "error": ""})
        return [
            mock.patch.object(polishrun.screenshot, "find_browser", return_value="browser"),
            mock.patch.object(polishrun.preview, "find_site", return_value=info),
            mock.patch.object(polishrun.preview, "start", return_value=info),
            mock.patch.object(polishrun.preview, "stop"),
            mock.patch.object(polishrun.preview, "url", return_value=None),
            mock.patch.object(polishrun.screenshot, "capture", capture),
            mock.patch.object(polishrun.screenshot, "gallery", return_value="/tmp/gallery.html"),
        ], capture

    def test_off_runs_no_extra_passes(self):
        replies = [
            '<tool name="write">{"path": "index.html", "content": "<h1>Hi</h1>"}</tool>',
            "[U] Built the site.",
        ]
        out, history, seen, complete = self.run_agent(replies, auto_polish=False)
        self.assertEqual(out, "[U] Built the site.")
        self.assertEqual(complete.call_count, 2)
        self.assertEqual(len(history), 4)

    def test_two_passes_after_build(self):
        replies = [
            '<tool name="write">{"path": "index.html", "content": "<h1>Hi</h1>"}</tool>',
            "[U] Built the site.",
            '<tool name="edit">{"path": "index.html", "old": "<h1>Hi</h1>", "new": "<h1>Hi there</h1>"}</tool>',
            "[U] Pass 1 fixed the heading.",
            "[U] Pass 2 fixed spacing.",
        ]
        passes = []
        out, history, seen, complete = self.run_agent(
            replies, auto_polish=True, on_polish=lambda number, total: passes.append((number, total)),
        )
        self.assertEqual(passes, [(1, 2), (2, 2)])
        self.assertEqual(out, "[U] Pass 2 fixed spacing.")
        self.assertEqual(complete.call_count, 5)
        self.assertEqual(replies, [])
        with open(os.path.join(self.root, "index.html"), encoding="utf-8") as file:
            self.assertEqual(file.read(), "<h1>Hi there</h1>")
        prompts = [m["content"] for m in history if m["role"] == "user" and m["content"].startswith("Automatic polish pass")]
        self.assertEqual(len(prompts), 2)
        self.assertIn("pass 1 of 2", prompts[0])
        self.assertIn("http.server", prompts[0])
        self.assertIn("Pass 1 fixed the heading.", history[-3]["content"])
        self.assertIn("pass 2 of 2", prompts[1])
        self.assertIn("This is the last pass", prompts[1])
        self.assertEqual(history[-1], {"role": "assistant", "content": "[U] Pass 2 fixed spacing."})
        self.assertIn("make a site", prompts[0])

    def test_no_passes_when_nothing_changed(self):
        with open(os.path.join(self.root, "a.txt"), "w", encoding="utf-8") as file:
            file.write("hello")
        replies = [
            '<tool name="read">{"path": "a.txt"}</tool>',
            "[U] It says hello.",
        ]
        passes = []
        out, history, seen, complete = self.run_agent(
            replies, user_text="what is in a.txt", auto_polish=True,
            on_polish=lambda number, total: passes.append((number, total)),
        )
        self.assertEqual(out, "[U] It says hello.")
        self.assertEqual(passes, [])
        self.assertEqual(complete.call_count, 2)

    def test_subagent_write_starts_passes(self):
        replies = [
            '<tool name="agent">{"agent": "general-purpose", "prompt": "make the file"}</tool>',
            '<tool name="write">{"path": "a.txt", "content": "hi"}</tool>',
            "[U] Subagent made a.txt.",
            "[U] Main done.",
            "[U] Pass 1 checked it.",
            "[U] Pass 2 polished it.",
        ]
        passes = []
        out, history, seen, complete = self.run_agent(
            replies, auto_polish=True, on_polish=lambda number, total: passes.append((number, total)),
        )
        self.assertEqual(passes, [(1, 2), (2, 2)])
        self.assertEqual(out, "[U] Pass 2 polished it.")
        self.assertEqual(complete.call_count, 6)

    def test_bash_change_starts_passes(self):
        replies = [
            '<tool name="bash">{"command": "make-site"}</tool>',
            "[U] Built the site with a script.",
            "[U] Pass 1 fixed the styles.",
            "[U] Pass 2 polished the layout.",
        ]
        passes = []
        real_tool = agent._tool

        def fake_tool(name, args, root, mode, depth, sessions=None, agent_name=None, report_only=False):
            if name == "bash":
                with open(os.path.join(self.root, "index.html"), "w", encoding="utf-8") as file:
                    file.write("<h1>Hi</h1>")
                return "(no output)"
            return real_tool(name, args, root, mode, depth, sessions, agent_name, report_only)

        with mock.patch.object(agent, "_tool", side_effect=fake_tool):
            out, history, seen, complete = self.run_agent(
                replies, auto_polish=True, on_polish=lambda number, total: passes.append((number, total)),
            )
        self.assertEqual(passes, [(1, 2), (2, 2)])
        self.assertEqual(out, "[U] Pass 2 polished the layout.")
        self.assertEqual(complete.call_count, 4)
        self.assertTrue(os.path.isfile(os.path.join(self.root, "index.html")))
        prompts = [m["content"] for m in history if m["role"] == "user" and m["content"].startswith("Automatic polish pass")]
        self.assertIn("python -m http.server", prompts[0])
        self.assertIn("no Chrome or Edge browser", prompts[0])

    def test_site_check_report_in_prompt(self):
        replies = [
            '<tool name="write">{"path": "index.html", "content": "<h1>Hi</h1><img src=\\"nope.png\\">"}</tool>',
            "[U] Built it.",
            "[U] Pass 1 done.",
            "[U] Pass 2 done.",
        ]
        out, history, seen, complete = self.run_agent(replies, auto_polish=True)
        self.assertEqual(out, "[U] Pass 2 done.")
        prompt = [m["content"] for m in history if m["content"].startswith("Automatic polish pass")][0]
        self.assertIn("Built-in site check result:", prompt)
        self.assertIn('points to a missing file', prompt)
        self.assertIn("no <meta", prompt)
        self.assertIn("no Chrome or Edge browser", prompt)

    def test_pass_count_setting_controls_agent(self):
        polish.set_passes(1)
        replies = [
            '<tool name="write">{"path": "a.txt", "content": "hi"}</tool>',
            "[U] Built it.",
            "[U] Single pass done.",
        ]
        passes = []
        out, history, seen, complete = self.run_agent(
            replies, auto_polish=True, on_polish=lambda number, total: passes.append((number, total)),
        )
        self.assertEqual(passes, [(1, 1)])
        self.assertEqual(out, "[U] Single pass done.")
        prompt = [m["content"] for m in history if m["content"].startswith("Automatic polish pass")][0]
        self.assertIn("pass 1 of 1", prompt)
        self.assertIn("This is the last pass", prompt)
        self.assertEqual(history[-1]["content"], "[U] Single pass done.")

    def test_screenshots_attached_and_history_is_cleaned(self):
        shot_path = self.make_shot()
        replies = [
            '<tool name="write">{"path": "index.html", "content": "<h1>Hi</h1>"}</tool>',
            "[U] Built the site.",
            '<tool name="edit">{"path": "index.html", "old": "<h1>Hi</h1>", "new": "<h1>Hi!</h1>"}</tool>',
            "[U] Pass 1 fixed it.",
            "[U] Pass 2 polished it.",
        ]
        seen = []

        def fake(candidates, system, messages, on_text=None, on_thinking=None):
            seen.append(copy.deepcopy(messages[-1]))
            return replies.pop(0)

        patches, capture = self.shot_patches(shot_path)
        with mock.patch.object(chat, "_candidates", return_value=[]), \
             mock.patch.object(chat, "_complete", side_effect=fake):
            for patcher in patches:
                patcher.start()
                self.addCleanup(patcher.stop)
            history = []
            out = agent.run("make a site", history, self.root, auto_polish=True)
        self.assertEqual(out, "[U] Pass 2 polished it.")
        self.assertEqual(capture.call_count, 2)
        image_messages = [item for item in seen if isinstance(item["content"], list)]
        self.assertEqual(len(image_messages), 2)
        parts = image_messages[0]["content"]
        self.assertEqual(parts[0]["type"], "text")
        self.assertIn("Screenshots of the page at 320, 768 and 1280 pixels wide are attached", parts[0]["text"])
        self.assertIn("Built-in site check result:", parts[0]["text"])
        self.assertEqual(parts[1], {
            "type": "image",
            "media_type": "image/png",
            "data": screenshot.read_data(shot_path),
        })
        for item in history:
            self.assertIsInstance(item["content"], str)
        self.assertTrue(any("[Screenshots were attached to this message:" in item["content"] for item in history))
        self.assertEqual(history[-1]["content"], "[U] Pass 2 polished it.")

    def test_image_rejection_falls_back_to_text_only(self):
        shot_path = self.make_shot()
        replies = [
            '<tool name="write">{"path": "index.html", "content": "<h1>Built</h1>"}</tool>',
            "[U] Built the site.",
            "[U] Pass 1 done.",
            "[U] Pass 2 done.",
        ]
        image_attempts = []

        def fake(candidates, system, messages, on_text=None, on_thinking=None):
            last = messages[-1]["content"]
            if isinstance(last, list):
                image_attempts.append(copy.deepcopy(last))
                raise chat.ChatError("HTTP 400 Bad Request: image input is not supported")
            return replies.pop(0)

        patches, capture = self.shot_patches(shot_path)
        with mock.patch.object(chat, "_candidates", return_value=[]), \
             mock.patch.object(chat, "_complete", side_effect=fake):
            for patcher in patches:
                patcher.start()
                self.addCleanup(patcher.stop)
            history = []
            out = agent.run("make a site", history, self.root, auto_polish=True)
        self.assertEqual(out, "[U] Pass 2 done.")
        self.assertEqual(len(image_attempts), 1)
        self.assertEqual(capture.call_count, 1)
        self.assertEqual(image_attempts[0][0]["type"], "text")
        self.assertIn("Screenshots of the page at 320, 768 and 1280 pixels wide are attached", image_attempts[0][0]["text"])
        prompts = [item["content"] for item in history if isinstance(item["content"], str) and item["content"].startswith("Automatic polish pass")]
        self.assertEqual(len(prompts), 2)
        self.assertIn("not attached to this message", prompts[0])
        self.assertIn("so you cannot see them", prompts[0])
        self.assertIn(shot_path, prompts[0])
        self.assertIn("/tmp/gallery.html", prompts[0])
        self.assertNotIn("are attached to this message", prompts[0])
        for item in history:
            self.assertIsInstance(item["content"], str)

    def test_screenshots_reused_when_pass_one_changes_nothing(self):
        shot_path = self.make_shot()
        replies = [
            '<tool name="write">{"path": "index.html", "content": "<h1>Hi</h1>"}</tool>',
            "[U] Built the site.",
            "[U] Pass 1 found nothing.",
            "[U] Pass 2 is done.",
        ]
        seen = []

        def fake(candidates, system, messages, on_text=None, on_thinking=None):
            seen.append(copy.deepcopy(messages[-1]))
            return replies.pop(0)

        patches, capture = self.shot_patches(shot_path)
        with mock.patch.object(chat, "_candidates", return_value=[]), \
             mock.patch.object(chat, "_complete", side_effect=fake):
            for patcher in patches:
                patcher.start()
                self.addCleanup(patcher.stop)
            history = []
            out = agent.run("make a site", history, self.root, auto_polish=True)
        self.assertEqual(out, "[U] Pass 2 is done.")
        self.assertEqual(capture.call_count, 1)
        image_messages = [item for item in seen if isinstance(item["content"], list)]
        self.assertEqual(len(image_messages), 2)

    def test_running_preview_server_is_kept(self):
        shot_path = self.make_shot()
        replies = [
            '<tool name="write">{"path": "index.html", "content": "<h1>Hi</h1>"}</tool>',
            "[U] Built the site.",
            "[U] Pass 1 done.",
            "[U] Pass 2 done.",
        ]
        patches, capture = self.shot_patches(shot_path)
        with mock.patch.object(chat, "_candidates", return_value=[]), \
             mock.patch.object(chat, "_complete", side_effect=lambda *a, **k: replies.pop(0)):
            for patcher in patches:
                patcher.start()
                self.addCleanup(patcher.stop)
            polishrun.preview.url.return_value = "http://127.0.0.1:9999/"
            stop_mock = polishrun.preview.stop
            history = []
            out = agent.run("make a site", history, self.root, auto_polish=True)
        self.assertEqual(out, "[U] Pass 2 done.")
        stop_mock.assert_not_called()

    def test_step_limit_in_pass_stops_politely(self):
        replies = [
            '<tool name="write">{"path": "a.txt", "content": "hi"}</tool>',
            "[U] Built it.",
            '<tool name="ls">{"path": "."}</tool>',
            '<tool name="ls">{"path": "."}</tool>',
        ]
        passes = []
        printed = []
        with mock.patch.object(agent, "MAX_STEPS", 2):
            out, history, seen, complete = self.run_agent(
                replies, auto_polish=True, on_text=printed.append,
                on_polish=lambda number, total: passes.append((number, total)),
            )
        self.assertEqual(passes, [(1, 2)])
        self.assertEqual(out, "[U] Built it.")
        self.assertIn("Polish pass 1 of 2 stopped at the tool-step limit", "".join(printed))
        self.assertEqual(complete.call_count, 4)

    def test_error_in_pass_keeps_main_turn(self):
        replies = [
            '<tool name="write">{"path": "a.txt", "content": "hi"}</tool>',
            "[U] Built it.",
            chat.ChatError("down"),
        ]
        passes = []
        out, history, seen, complete = self.run_agent(
            replies, auto_polish=True,
            on_polish=lambda number, total: passes.append((number, total)),
        )
        self.assertEqual(passes, [(1, 2)])
        self.assertIn("[U] Built it.", out)
        self.assertIn("Polish pass 1 of 2 stopped: down", out)
        self.assertEqual(len(history), 4)
        self.assertFalse(any("Automatic polish pass" in m["content"] for m in history))
        self.assertEqual(complete.call_count, 3)

    def test_plan_mode_and_depth_skip_passes(self):
        replies = ["[U] Here is the plan."]
        history = []
        with mock.patch.object(chat, "_candidates", return_value=[]), \
             mock.patch.object(chat, "_complete", side_effect=lambda *a, **k: replies.pop(0)):
            out = agent.run("plan it", history, self.root, mode="plan", auto_polish=True)
        self.assertEqual(out, "[U] Here is the plan.")
        self.assertEqual(len(history), 2)
        sub_history = []
        replies = ['<tool name="write">{"path": "a.txt", "content": "x"}</tool>', "[U] Sub done."]
        with mock.patch.object(chat, "_candidates", return_value=[]), \
             mock.patch.object(chat, "_complete", side_effect=lambda *a, **k: replies.pop(0)):
            out = agent.run("task", sub_history, self.root, depth=1, auto_polish=True)
        self.assertEqual(out, "[U] Sub done.")
        self.assertEqual(len(sub_history), 4)

    def test_toggle_controls_agent_passes(self):
        replies = [
            '<tool name="write">{"path": "a.txt", "content": "hi"}</tool>',
            "[U] Built it.",
            "[U] Pass 1.",
            "[U] Pass 2.",
        ]
        polish.set_enabled(False)
        self.assertFalse(polish.is_enabled())
        out, history, seen, complete = self.run_agent(replies[:2], auto_polish=polish.is_enabled())
        self.assertEqual(out, "[U] Built it.")
        self.assertEqual(complete.call_count, 2)
        polish.set_enabled(True)
        replies = [
            '<tool name="write">{"path": "b.txt", "content": "hi"}</tool>',
            "[U] Built b.",
            "[U] Pass 1.",
            "[U] Pass 2.",
        ]
        out, history, seen, complete = self.run_agent(replies, auto_polish=polish.is_enabled())
        self.assertEqual(out, "[U] Pass 2.")
        self.assertEqual(complete.call_count, 4)

    def test_polish_now_runs_passes_on_existing_history(self):
        with open(os.path.join(self.root, "index.html"), "w", encoding="utf-8") as file:
            file.write("<h1>Hi</h1>")
        history = [
            {"role": "user", "content": "make a cafe site"},
            {"role": "assistant", "content": "[U] Built it."},
            {"role": "user", "content": "Automatic polish pass 1 of 2. Old pass."},
            {"role": "assistant", "content": "[U] Old pass."},
        ]
        replies = ["[U] New pass 1.", "[U] New pass 2."]
        passes = []
        with mock.patch.object(chat, "_candidates", return_value=[]), \
             mock.patch.object(chat, "_complete", side_effect=lambda *a, **k: replies.pop(0)) as complete:
            out = agent.polish_now(history, self.root, on_polish=lambda number, total: passes.append((number, total)))
        self.assertEqual(out, "[U] New pass 2.")
        self.assertEqual(passes, [(1, 2), (2, 2)])
        self.assertEqual(complete.call_count, 2)
        prompts = [
            item["content"] for item in history[4:]
            if item["role"] == "user" and isinstance(item["content"], str) and item["content"].startswith("Automatic polish pass")
        ]
        self.assertEqual(len(prompts), 2)
        self.assertIn("make a cafe site", prompts[0])
        self.assertIn("Built-in site check result:", prompts[0])


if __name__ == "__main__":
    unittest.main()
