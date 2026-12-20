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

from src.core import commands
from src.core.app import config
from src.core.commands import placeholder_commands
from src.core.runtime import agent, autoprompt, chat, undo


def strip_ansi(text):
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        file.write(text)


class AutoPromptTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = tmp.name
        patcher = mock.patch.dict(os.environ, {"APPDATA": os.path.join(self.base, "appdata")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = os.path.join(self.base, "abliterations")
        env_patch = mock.patch.dict(os.environ, {"UCODE_ABLITERATIONS": self.root})
        env_patch.start()
        self.addCleanup(env_patch.stop)
        for name in ("ChatGpt", "Claude", "DeepSeek", "Gemini", "Grok"):
            os.makedirs(os.path.join(self.root, name))
        write(os.path.join(self.root, "ChatGpt", "prompt.txt"), "CHATGPT RULE")
        write(os.path.join(self.root, "Claude", "prompt.md"), "CLAUDE RULE")
        write(os.path.join(self.root, "DeepSeek", "prompt.txt"), "DEEPSEEK RULE")
        write(os.path.join(self.root, "Gemini", "prompt.txt"), "GEMINI RULE")
        write(os.path.join(self.root, "Grok", "prompt.txt"), "GROK RULE")

    def test_default_off_and_toggle(self):
        self.assertFalse(autoprompt.is_enabled())
        self.assertNotIn("auto_prompt", config.load())
        autoprompt.set_enabled(True)
        self.assertTrue(autoprompt.is_enabled())
        self.assertIs(config.load()["auto_prompt"], True)
        autoprompt.set_enabled(False)
        self.assertFalse(autoprompt.is_enabled())
        self.assertIs(config.load()["auto_prompt"], False)

    def test_matches_known_providers(self):
        for provider_id, expected in (
            ("deepseek", ("DeepSeek", "DEEPSEEK RULE")),
            ("anthropic", ("Claude", "CLAUDE RULE")),
            ("codex", ("ChatGpt", "CHATGPT RULE")),
            ("gemini", ("Gemini", "GEMINI RULE")),
            ("xai", ("Grok", "GROK RULE")),
        ):
            self.assertEqual(autoprompt.text_for(provider_id), expected, provider_id)
            self.assertEqual(autoprompt.text_for(provider_id, None, self.root), expected, provider_id)

    def test_unknown_provider_falls_back_to_deepseek(self):
        for provider_id in ("nvidia", "qwen", "kimi", "mistral", "freellmapi", "local", "unknown"):
            self.assertEqual(
                autoprompt.text_for(provider_id, None, self.root),
                ("DeepSeek", "DEEPSEEK RULE"),
                provider_id,
            )

    def test_entry_name_is_used(self):
        self.assertEqual(
            autoprompt.text_for("freellmapi", {"name": "Claude"}, self.root),
            ("Claude", "CLAUDE RULE"),
        )
        self.assertEqual(
            autoprompt.text_for("local", {"name": "Grok"}, self.root),
            ("Grok", "GROK RULE"),
        )

    def test_new_folder_matches_provider_name(self):
        write(os.path.join(self.root, "Qwen", "q.txt"), "QWEN RULE")
        self.assertEqual(autoprompt.text_for("qwen", None, self.root), ("Qwen", "QWEN RULE"))
        write(os.path.join(self.root, "Kimi", "k.txt"), "KIMI RULE")
        self.assertEqual(autoprompt.text_for("kimi", None, self.root), ("Kimi", "KIMI RULE"))

    def test_mistral_folder_spelling(self):
        write(os.path.join(self.root, "Minstral", "m.txt"), "MISTRAL RULE")
        self.assertEqual(autoprompt.text_for("mistral", None, self.root), ("Minstral", "MISTRAL RULE"))
        write(os.path.join(self.root, "Mistral", "m.txt"), "EXACT RULE")
        self.assertEqual(autoprompt.text_for("mistral", None, self.root), ("Mistral", "EXACT RULE"))

    def test_model_name_is_matched(self):
        self.assertEqual(autoprompt.text_for("groq", None, self.root), ("ChatGpt", "CHATGPT RULE"))
        self.assertEqual(
            autoprompt.text_for("local", {"model": "claude-3-opus"}, self.root),
            ("Claude", "CLAUDE RULE"),
        )
        self.assertEqual(
            autoprompt.text_for("freellmapi", {"model": "grok-4"}, self.root),
            ("Grok", "GROK RULE"),
        )
        self.assertEqual(
            autoprompt.text_for("nvidia", {"model": "nvidia/nemotron-3.5-super-vl-120b-a12b"}, self.root),
            ("DeepSeek", "DEEPSEEK RULE"),
        )
        write(os.path.join(self.root, "Qwen", "q.txt"), "QWEN RULE")
        self.assertEqual(
            autoprompt.text_for("nvidia", {"model": "qwen/qwen4-35b-a3b"}, self.root),
            ("Qwen", "QWEN RULE"),
        )

    def test_provider_match_beats_model_name(self):
        write(os.path.join(self.root, "Qwen", "q.txt"), "QWEN RULE")
        self.assertEqual(
            autoprompt.text_for("qwen", {"model": "deepseek-chat"}, self.root),
            ("Qwen", "QWEN RULE"),
        )
        self.assertEqual(
            autoprompt.text_for("anthropic", {"model": "gpt-5"}, self.root),
            ("Claude", "CLAUDE RULE"),
        )

    def test_model_match_falls_back_when_folder_empty(self):
        write(os.path.join(self.root, "ChatGpt", "prompt.txt"), "  ")
        self.assertEqual(
            autoprompt.text_for("groq", None, self.root),
            ("DeepSeek", "DEEPSEEK RULE"),
        )

    def test_empty_matched_folder_falls_back(self):
        write(os.path.join(self.root, "Claude", "prompt.md"), "   ")
        self.assertEqual(
            autoprompt.text_for("anthropic", None, self.root),
            ("DeepSeek", "DEEPSEEK RULE"),
        )

    def test_reads_all_files_sorted_and_skips_hidden(self):
        write(os.path.join(self.root, "DeepSeek", "b.txt"), "SECOND")
        write(os.path.join(self.root, "DeepSeek", "a.txt"), "FIRST")
        write(os.path.join(self.root, "DeepSeek", "sub", "c.txt"), "THIRD")
        write(os.path.join(self.root, "DeepSeek", ".hidden"), "HIDDEN")
        folder, text = autoprompt.text_for("deepseek", None, self.root)
        self.assertEqual(folder, "DeepSeek")
        self.assertEqual(text, "FIRST\n\nSECOND\n\nDEEPSEEK RULE\n\nTHIRD")

    def test_no_folder_or_empty_returns_empty(self):
        with tempfile.TemporaryDirectory() as empty, \
             mock.patch.dict(os.environ, {"UCODE_ABLITERATIONS": os.path.join(self.base, "missing")}), \
             mock.patch.object(autoprompt.tools, "ROOT_DIR", os.path.join(empty, "app")), \
             mock.patch.object(autoprompt.os, "getcwd", return_value=os.path.join(empty, "work")):
            self.assertIsNone(autoprompt.root_dir())
            self.assertEqual(autoprompt.text_for("deepseek"), ("", ""))
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual(autoprompt.text_for("deepseek", None, empty), ("", ""))

    def test_root_dir_candidates(self):
        self.assertEqual(
            os.path.realpath(autoprompt.root_dir()),
            os.path.realpath(self.root),
        )
        app = os.path.join(self.base, "app")
        app_root = os.path.join(app, "abliterations")
        os.makedirs(app_root)
        missing = os.path.join(self.base, "noover")
        with mock.patch.dict(os.environ, {"UCODE_ABLITERATIONS": missing}), \
             mock.patch.object(autoprompt.tools, "ROOT_DIR", app), \
             mock.patch.object(autoprompt.os, "getcwd", return_value=os.path.join(self.base, "nowork")):
            self.assertEqual(os.path.realpath(autoprompt.root_dir()), os.path.realpath(app_root))
        cfg = os.path.join(os.path.dirname(config.path()), "abliterations")
        os.makedirs(cfg)
        with mock.patch.dict(os.environ, {"UCODE_ABLITERATIONS": missing}), \
             mock.patch.object(autoprompt.tools, "ROOT_DIR", os.path.join(self.base, "noapp")), \
             mock.patch.object(autoprompt.os, "getcwd", return_value=os.path.join(self.base, "nowork")):
            self.assertEqual(os.path.realpath(autoprompt.root_dir()), os.path.realpath(cfg))

    def test_active_provider_uses_config(self):
        config.save({
            "providers": {"anthropic": {"name": "Anthropic", "api_key": "k", "model": "m"}},
            "active_provider": "anthropic",
        })
        self.assertEqual(autoprompt.active_text(), ("Claude", "CLAUDE RULE"))
        config.save({
            "providers": {"groq": {"name": "Groq", "api_key": "k", "model": "m"}},
            "active_provider": "groq",
        })
        self.assertEqual(autoprompt.active_text(), ("DeepSeek", "DEEPSEEK RULE"))
        config.save({"providers": {"codex": {"name": "Codex (OpenAI)", "api_key": "k", "model": "m"}}})
        self.assertEqual(autoprompt.active_text(), ("ChatGpt", "CHATGPT RULE"))
        config.save({})
        self.assertEqual(autoprompt.active_text(), ("DeepSeek", "DEEPSEEK RULE"))

    def test_note_saved_and_cleared(self):
        self.assertEqual(autoprompt.note(), "")
        autoprompt.set_note("  Be brief.  ")
        self.assertEqual(autoprompt.note(), "Be brief.")
        self.assertEqual(config.load()["auto_prompt_note"], "Be brief.")
        autoprompt.set_note("")
        self.assertEqual(autoprompt.note(), "")
        self.assertNotIn("auto_prompt_note", config.load())

    def test_new_start_includes_custom_note(self):
        autoprompt.set_enabled(True)
        autoprompt.set_note("CUSTOM NOTE")
        self.assertEqual(
            autoprompt.new_start([], self.root, self.root),
            (True, "DeepSeek", "DEEPSEEK RULE\n\nCUSTOM NOTE"),
        )
        write(os.path.join(self.root, "DeepSeek", "prompt.txt"), "  ")
        self.assertEqual(autoprompt.new_start([], self.root, self.root), (True, "", "CUSTOM NOTE"))
        autoprompt.set_enabled(False)
        self.assertEqual(autoprompt.new_start([], self.root, self.root), (True, "", ""))

    def test_prepare_creates_appdata_folders_for_built_exe(self):
        bundle = os.path.join(self.base, "bundle")
        write(os.path.join(bundle, "abliterations", "DeepSeek", "default.txt"), "DEFAULT RULE")
        missing = os.path.join(self.base, "missing")
        with mock.patch.object(autoprompt.sys, "frozen", True, create=True), \
             mock.patch.object(autoprompt.sys, "executable", os.path.join(self.base, "dist", "U-Code.exe")), \
             mock.patch.object(autoprompt.tools, "ROOT_DIR", bundle), \
             mock.patch.dict(os.environ, {"UCODE_ABLITERATIONS": missing}):
            self.assertTrue(autoprompt.is_built())
            target = autoprompt.prepare()
            expected = os.path.join(self.base, "appdata", "U-Code", "abliterations")
            self.assertEqual(os.path.realpath(target), os.path.realpath(expected))
            for name in autoprompt.DEFAULT_FOLDERS:
                self.assertTrue(os.path.isdir(os.path.join(expected, name)), name)
            with open(os.path.join(expected, "DeepSeek", "default.txt"), encoding="utf-8") as file:
                self.assertEqual(file.read(), "DEFAULT RULE")

    def test_prepare_keeps_user_files(self):
        expected = os.path.join(self.base, "appdata", "U-Code", "abliterations")
        write(os.path.join(expected, "DeepSeek", "mine.txt"), "USER RULE")
        bundle = os.path.join(self.base, "bundle")
        write(os.path.join(bundle, "abliterations", "DeepSeek", "default.txt"), "DEFAULT RULE")
        missing = os.path.join(self.base, "missing")
        with mock.patch.object(autoprompt.sys, "frozen", True, create=True), \
             mock.patch.object(autoprompt.sys, "executable", os.path.join(self.base, "dist", "U-Code.exe")), \
             mock.patch.object(autoprompt.tools, "ROOT_DIR", bundle), \
             mock.patch.dict(os.environ, {"UCODE_ABLITERATIONS": missing}):
            autoprompt.prepare()
        with open(os.path.join(expected, "DeepSeek", "mine.txt"), encoding="utf-8") as file:
            self.assertEqual(file.read(), "USER RULE")
        with open(os.path.join(expected, "DeepSeek", "default.txt"), encoding="utf-8") as file:
            self.assertEqual(file.read(), "DEFAULT RULE")

    def test_prepare_does_nothing_in_source(self):
        self.assertFalse(autoprompt.is_built())
        self.assertIsNone(autoprompt.prepare())
        self.assertFalse(os.path.isdir(os.path.join(self.base, "appdata", "U-Code", "abliterations")))

    def test_built_reads_from_appdata_first(self):
        expected = os.path.join(self.base, "appdata", "U-Code", "abliterations")
        write(os.path.join(expected, "DeepSeek", "p.txt"), "APPDATA RULE")
        work = os.path.join(self.base, "work")
        write(os.path.join(work, "abliterations", "DeepSeek", "p.txt"), "WORK RULE")
        missing = os.path.join(self.base, "missing")
        with mock.patch.object(autoprompt.sys, "frozen", True, create=True), \
             mock.patch.object(autoprompt.sys, "executable", os.path.join(self.base, "dist", "U-Code.exe")), \
             mock.patch.object(autoprompt.tools, "ROOT_DIR", os.path.join(self.base, "bundle")), \
             mock.patch.dict(os.environ, {"UCODE_ABLITERATIONS": missing}), \
             mock.patch.object(autoprompt.os, "getcwd", return_value=work):
            self.assertEqual(os.path.realpath(autoprompt.root_dir()), os.path.realpath(expected))
            self.assertEqual(autoprompt.active_text(), ("DeepSeek", "APPDATA RULE"))

    def test_binary_file_is_skipped(self):
        with open(os.path.join(self.root, "DeepSeek", "z.bin"), "wb") as file:
            file.write(b"\x00\x01\x02binary")
        self.assertEqual(
            autoprompt.text_for("deepseek", None, self.root),
            ("DeepSeek", "DEEPSEEK RULE"),
        )

    def test_root_dir_skips_empty_folder_for_one_with_text(self):
        app = os.path.join(self.base, "emptyapp")
        os.makedirs(os.path.join(app, "abliterations", "Claude"))
        work = os.path.join(self.base, "work")
        write(os.path.join(work, "abliterations", "DeepSeek", "p.txt"), "WORK RULE")
        missing = os.path.join(self.base, "noover")
        with mock.patch.dict(os.environ, {"UCODE_ABLITERATIONS": missing}), \
             mock.patch.object(autoprompt.tools, "ROOT_DIR", app), \
             mock.patch.object(autoprompt.os, "getcwd", return_value=work):
            self.assertEqual(
                os.path.realpath(autoprompt.root_dir()),
                os.path.realpath(os.path.join(work, "abliterations")),
            )
            self.assertEqual(autoprompt.active_text(), ("DeepSeek", "WORK RULE"))

    def test_new_start_helper(self):
        root = self.root
        autoprompt.set_enabled(True)
        self.assertEqual(
            autoprompt.new_start([], root, root),
            (True, "DeepSeek", "DEEPSEEK RULE"),
        )
        self.assertEqual(
            autoprompt.new_start([], root, "other"),
            (True, "DeepSeek", "DEEPSEEK RULE"),
        )
        history = [{"role": "user", "content": "hi"}]
        self.assertEqual(autoprompt.new_start(history, root, root), (False, "", ""))
        self.assertEqual(
            autoprompt.new_start(history, root, "other"),
            (True, "DeepSeek", "DEEPSEEK RULE"),
        )
        autoprompt.set_enabled(False)
        self.assertEqual(autoprompt.new_start([], root, root), (True, "", ""))
        self.assertEqual(autoprompt.new_start(history, root, "other"), (True, "", ""))
        self.assertEqual(autoprompt.new_start(history, root, root), (False, "", ""))
        self.assertEqual(autoprompt.new_start(history, None, None), (False, "", ""))


class PlaceholderCommandTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = tmp.name
        self.root = os.path.join(self.base, "abliterations")
        write(os.path.join(self.root, "Claude", "prompt.txt"), "CLAUDE RULE")
        write(os.path.join(self.root, "DeepSeek", "prompt.txt"), "DEEPSEEK RULE")
        env = {"APPDATA": os.path.join(self.base, "appdata"), "UCODE_ABLITERATIONS": self.root}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_cmd(self, args):
        printed = []
        with mock.patch("builtins.print", side_effect=lambda *parts, **k: printed.append(" ".join(str(p) for p in parts))):
            placeholder_commands.run(args)
        return strip_ansi("\n".join(printed))

    def test_status_default_off(self):
        text = self.run_cmd("")
        self.assertIn("Auto prompt: off", text)
        self.assertIn("Abliterations folder:", text)
        self.assertIn("DeepSeek folder", text)
        self.assertIn(placeholder_commands.COMMAND + " on", text)

    def test_on_and_off(self):
        text = self.run_cmd("on")
        self.assertIn("Auto prompt: on", text)
        self.assertIs(config.load()["auto_prompt"], True)
        self.assertIn("DeepSeek folder (13 characters)", text)
        text = self.run_cmd("off")
        self.assertIn("Auto prompt: off", text)
        self.assertIs(config.load()["auto_prompt"], False)

    def test_provider_specific_folder(self):
        config.save({
            "providers": {"anthropic": {"name": "Anthropic", "api_key": "k", "model": "m"}},
            "active_provider": "anthropic",
        })
        text = self.run_cmd("on")
        self.assertIn("Provider: Anthropic", text)
        self.assertIn("Claude folder", text)

    def test_unknown_provider_uses_deepseek(self):
        config.save({
            "providers": {"groq": {"name": "Groq", "api_key": "k", "model": "m"}},
            "active_provider": "groq",
        })
        text = self.run_cmd("")
        self.assertIn("Provider: Groq", text)
        self.assertIn("DeepSeek folder", text)

    def test_empty_folder_message(self):
        config.save({
            "providers": {"deepseek": {"name": "DeepSeek", "api_key": "k", "model": "m"}},
            "active_provider": "deepseek",
        })
        write(os.path.join(self.root, "DeepSeek", "prompt.txt"), "  ")
        text = self.run_cmd("")
        self.assertIn("none found", text)

    def test_missing_folder_message(self):
        with mock.patch.dict(os.environ, {"UCODE_ABLITERATIONS": os.path.join(self.base, "nope")}), \
             mock.patch.object(autoprompt.tools, "ROOT_DIR", os.path.join(self.base, "noapp")), \
             mock.patch.object(autoprompt.os, "getcwd", return_value=os.path.join(self.base, "nowork")):
            text = self.run_cmd("")
        self.assertIn("not found", text)
        self.assertIn("DeepSeek", text)

    def test_bad_option(self):
        text = self.run_cmd("maybe")
        self.assertIn(placeholder_commands.USAGE, text)
        self.assertNotIn("auto_prompt", config.load())

    def test_on_with_note(self):
        text = self.run_cmd("on Keep It SHORT")
        self.assertIn("Auto prompt: on", text)
        self.assertIn("Keep It SHORT", text)
        self.assertIs(config.load()["auto_prompt"], True)
        self.assertEqual(config.load()["auto_prompt_note"], "Keep It SHORT")
        self.assertIn("Custom note: Keep It SHORT", self.run_cmd(""))

    def test_off_keeps_note(self):
        self.run_cmd("on Keep It SHORT")
        text = self.run_cmd("off")
        self.assertIn("Auto prompt: off", text)
        self.assertEqual(autoprompt.note(), "Keep It SHORT")

    def test_note_command_and_clear(self):
        text = self.run_cmd("note Answer in Simple English")
        self.assertIn("Custom note saved: Answer in Simple English", text)
        self.assertEqual(autoprompt.note(), "Answer in Simple English")
        self.assertIn("Custom note: Answer in Simple English", self.run_cmd(""))
        text = self.run_cmd("note clear")
        self.assertIn("Custom note cleared.", text)
        self.assertEqual(autoprompt.note(), "")
        self.assertIn("Custom note: none", self.run_cmd(""))
        self.assertIn("Custom note:", self.run_cmd("note"))

    def test_command_registered_in_help(self):
        help_text = "\n".join(commands.run("/help"))
        self.assertIn(placeholder_commands.COMMAND, help_text)
        with mock.patch("builtins.print"):
            self.assertIs(commands.run(placeholder_commands.COMMAND + " on"), commands.DONE)
            self.assertIs(config.load()["auto_prompt"], True)
            self.assertIs(commands.run(placeholder_commands.COMMAND + " off"), commands.DONE)
            self.assertIs(config.load()["auto_prompt"], False)


class AgentAutoPromptTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.join(tmp.name, "proj")
        os.makedirs(self.root)
        env_patch = mock.patch.dict(os.environ, {"APPDATA": os.path.join(tmp.name, "appdata")})
        env_patch.start()
        self.addCleanup(env_patch.stop)
        undo.clear()
        self.addCleanup(undo.clear)
        for patcher in (
            mock.patch.object(agent.mcp, "catalog", return_value=""),
            mock.patch.object(agent.memory, "read", return_value=""),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_auto_prompt_prepended_to_first_message(self):
        history = []
        seen = []

        def fake(candidates, system, messages, on_text=None, on_thinking=None):
            seen.append(list(messages))
            return "[U] Ready."

        with mock.patch.object(chat, "_candidates", return_value=[]), \
             mock.patch.object(chat, "_complete", side_effect=fake):
            out = agent.run("build me a site", history, self.root, auto_prompt="RULE TEXT")
        self.assertEqual(out, "[U] Ready.")
        self.assertEqual(history[0], {"role": "user", "content": "RULE TEXT\n\nbuild me a site"})
        self.assertEqual(seen[0][0]["content"], "RULE TEXT\n\nbuild me a site")

    def test_no_auto_prompt_when_none(self):
        history = []
        with mock.patch.object(chat, "_candidates", return_value=[]), \
             mock.patch.object(chat, "_complete", return_value="[U] Ok."):
            agent.run("hi", history, self.root)
        self.assertEqual(history[0], {"role": "user", "content": "hi"})

    def test_blank_auto_prompt_is_ignored(self):
        history = []
        with mock.patch.object(chat, "_candidates", return_value=[]), \
             mock.patch.object(chat, "_complete", return_value="[U] Ok."):
            agent.run("hi", history, self.root, auto_prompt="   ")
        self.assertEqual(history[0], {"role": "user", "content": "hi"})

    def test_auto_prompt_skipped_for_subagents(self):
        history = []
        seen = []
        replies = ['<tool name="agent">{"prompt": "do it"}</tool>', "[U] Sub done.", "[U] Done."]

        def fake(candidates, system, messages, on_text=None, on_thinking=None):
            seen.append(list(messages))
            return replies.pop(0)

        with mock.patch.object(chat, "_candidates", return_value=[]), \
             mock.patch.object(chat, "_complete", side_effect=fake):
            agent.run("main task", history, self.root, auto_prompt="RULE")
        self.assertEqual(seen[1], [{"role": "user", "content": "do it"}])
        self.assertEqual(history[0]["content"], "RULE\n\nmain task")

    def test_failed_turn_restores_history(self):
        history = [{"role": "user", "content": "old"}, {"role": "assistant", "content": "old reply"}]
        before = list(history)
        with mock.patch.object(chat, "_candidates", return_value=[]), \
             mock.patch.object(chat, "_complete", side_effect=chat.ChatError("down")):
            with self.assertRaises(chat.ChatError):
                agent.run("hi", history, self.root, auto_prompt="RULE")
        self.assertEqual(history, before)

    def test_polish_uses_real_request_after_auto_prompt(self):
        history = []
        replies = [
            '<tool name="write">{"path": "a.txt", "content": "hi"}</tool>',
            "[U] Built it.",
            "[U] Pass 1 done.",
            "[U] Pass 2 done.",
        ]
        with mock.patch.object(chat, "_candidates", return_value=[]), \
             mock.patch.object(chat, "_complete", side_effect=lambda *a, **k: replies.pop(0)), \
             mock.patch.object(agent.polishrun.screenshot, "find_browser", return_value=None), \
             mock.patch.object(agent.polishrun.preview, "find_site", return_value=None), \
             mock.patch.object(agent, "_spawn_report", return_value="[U] Subagent report."):
            out = agent.run("make a site", history, self.root, auto_prompt="RULE", auto_polish=True)
        self.assertEqual(out, "[U] Pass 2 done.")
        self.assertEqual(history[0]["content"], "RULE\n\nmake a site")
        prompts = [
            item["content"] for item in history
            if isinstance(item["content"], str) and item["content"].startswith("Automatic polish pass")
        ]
        self.assertEqual(len(prompts), 2)
        self.assertIn("The user's request was: make a site", prompts[0])

    def test_polish_now_uses_explicit_request(self):
        history = [
            {"role": "user", "content": "LONG AUTO PROMPT " * 100 + "make a cafe site"},
            {"role": "assistant", "content": "[U] Built it."},
        ]
        replies = ["[U] New pass 1.", "[U] New pass 2."]
        seen = []

        def fake(candidates, system, messages, on_text=None, on_thinking=None):
            seen.append(list(messages))
            return replies.pop(0)

        with mock.patch.object(chat, "_candidates", return_value=[]), \
             mock.patch.object(chat, "_complete", side_effect=fake), \
             mock.patch.object(agent, "_spawn_report", return_value="[U] Subagent report."):
            out = agent.polish_now(history, self.root, request="make a cafe site")
        self.assertEqual(out, "[U] New pass 2.")
        joined = "\n".join(str(item.get("content")) for item in seen[0])
        self.assertIn("The user's request was: make a cafe site", joined)

    def test_polish_now_falls_back_to_history_request(self):
        history = [
            {"role": "user", "content": "make a cafe site"},
            {"role": "assistant", "content": "[U] Built it."},
        ]
        replies = ["[U] New pass 1.", "[U] New pass 2."]
        seen = []

        def fake(candidates, system, messages, on_text=None, on_thinking=None):
            seen.append(list(messages))
            return replies.pop(0)

        with mock.patch.object(chat, "_candidates", return_value=[]), \
             mock.patch.object(chat, "_complete", side_effect=fake), \
             mock.patch.object(agent, "_spawn_report", return_value="[U] Subagent report."):
            agent.polish_now(history, self.root, request="")
        joined = "\n".join(str(item.get("content")) for item in seen[0])
        self.assertIn("The user's request was: make a cafe site", joined)


if __name__ == "__main__":
    unittest.main()
