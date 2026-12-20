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
import zipfile
from unittest import mock

import build
from src.core.runtime import agent, tools


class BundleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.archive = os.path.join(cls.temp.name, "U-Code")
        build.build_unix(cls.archive)
        system_root = os.path.join(build.ROOT, "system")
        cls.system_files = sorted(
            os.path.relpath(os.path.join(folder, name), system_root).replace(os.sep, "/")
            for folder, _dirs, names in os.walk(system_root)
            for name in names
        )

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.root = os.path.join(self.temp.name, "project")
        os.makedirs(self.root, exist_ok=True)
        self.patches = (
            mock.patch.object(tools, "ROOT_DIR", self.archive),
            mock.patch.object(tools, "SYSTEM_DIR", os.path.join(self.archive, "system")),
            mock.patch.object(tools, "SKILLS_DIR", os.path.join(self.archive, "skills")),
        )
        for patcher in self.patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_archive_has_shebang_and_app_files(self):
        with open(self.archive, "rb") as file:
            self.assertEqual(file.readline(), b"#!/usr/bin/env python3\n")
        with zipfile.ZipFile(self.archive) as bundle:
            names = set(bundle.namelist())
            self.assertIsNone(bundle.testzip())
        for name in (
            "__main__.py", "ucode.py", "favicon.ico", "src/core/runtime/tools.py", "src/core/runtime/agent.py",
            "UCode/SYSTEM.md", "UCode/agents/test.md", "UCode/agents/security.md",
            "skills/refero-design/SKILL.md", "system/tool-description-glob.md",
        ):
            self.assertIn(name, names)
        self.assertFalse(any("__pycache__" in name for name in names))
        self.assertFalse(any(name.startswith("tests/") for name in names))
        actual = sorted(name[len("system/"):] for name in names if name.startswith("system/") and not name.endswith("/"))
        self.assertEqual(actual, self.system_files)

    def test_favicon_and_windows_icon_args(self):
        ico = os.path.join(build.ROOT, "favicon.ico")
        with open(ico, "rb") as file:
            data = file.read()
        self.assertEqual(data[:4], b"\x00\x00\x01\x00")
        count = int.from_bytes(data[4:6], "little")
        self.assertEqual(count, 7)
        sizes = set()
        for index in range(count):
            entry = data[6 + index * 16:6 + (index + 1) * 16]
            width = entry[0] or 256
            height = entry[1] or 256
            length = int.from_bytes(entry[8:12], "little")
            offset = int.from_bytes(entry[12:16], "little")
            self.assertEqual(width, height)
            self.assertLessEqual(offset + length, len(data))
            self.assertEqual(data[offset:offset + 8], b"\x89PNG\r\n\x1a\n")
            self.assertGreater(length, 100)
            sizes.add(width)
        self.assertEqual(sizes, {16, 24, 32, 48, 64, 128, 256})
        args = build.windows_args(os.path.join(self.temp.name, "work"))
        self.assertIn("--icon", args)
        self.assertEqual(args[args.index("--icon") + 1], ico)
        self.assertIn("--onefile", args)

    def test_system_and_skills_read_from_archive(self):
        self.assertEqual(tools.bundle_archive(), self.archive)
        listing = tools.run("system", {}, self.root)
        self.assertTrue(listing.startswith(str(len(self.system_files)) + " files. First names:"))
        text = tools.run("system", {"name": "tool-description-glob.md"}, self.root)
        self.assertIn("glob patterns", text)
        self.assertNotIn("<!--", text)
        self.assertIn("No system file", tools.run("system", {"name": "nope.md"}, self.root))
        self.assertIn("refero-design", tools.run("skill", {}, self.root))
        skill_text = tools.run("skill", {"name": "refero-design"}, self.root)
        self.assertIn("Research before design work", skill_text)
        ref = tools.run("skill", {"name": "refero-design", "file": "references/color.md"}, self.root)
        self.assertNotIn("No skill file", ref)
        found = tools.find_skill("refero-design")
        self.assertTrue(found.startswith(self.archive))
        for bad in ("../x.md", "/etc/passwd", "references/color.md/", "..\\x.md", "a/../b", "a//b"):
            self.assertIn("No skill file", tools.run("skill", {"name": "refero-design", "file": bad}, self.root))
        self.assertIn("No skill named", tools.run("skill", {"name": "../system"}, self.root))

    def test_user_skill_works_in_archive_mode(self):
        appdata = os.path.join(self.temp.name, "appdata")
        folder = os.path.join(appdata, "U-Code", "skills", "demo-skill")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "SKILL.md"), "w", encoding="utf-8") as file:
            file.write("---\nname: demo-skill\ndescription: >\n  Helps with\n  demo work\n---\n\n# Demo\n")
        with mock.patch.dict(os.environ, {"APPDATA": appdata}):
            listing = tools.run("skill", {}, self.root)
            self.assertIn("- demo-skill: Helps with demo work", listing)
            self.assertIn("refero-design", listing)
            self.assertEqual(tools.find_skill("demo-skill"), folder)
            self.assertIn("# Demo", tools.run("skill", {"name": "demo-skill"}, self.root))

    def test_agents_and_prompt_load_from_archive(self):
        saved = dict(agent._agents_cache)
        agent._agents_cache.update({"key": None, "agents": {}})
        self.addCleanup(lambda: agent._agents_cache.update(saved))
        appdata = os.path.join(self.temp.name, "appdata")
        with mock.patch.object(agent, "AGENTS_DIR", os.path.join(self.archive, "UCode", "agents")), \
             mock.patch.object(agent, "FULL_PROMPT_FILE", os.path.join(self.archive, "UCode", "FULL_SYSTEM_PROMPT.md")), \
             mock.patch.object(agent, "SYSTEM_PROMPT_FILE", os.path.join(self.archive, "UCode", "SYSTEM.md")), \
             mock.patch.object(agent.memory, "read", return_value=""), \
             mock.patch.dict(os.environ, {"APPDATA": appdata}):
            agents = agent.load_agents()
            for name in ("test", "security", "frontend", "review", "explore"):
                self.assertIn(name, agents)
                self.assertTrue(agents[name]["body"])
            prompt = agent._system_prompt()
            self.assertGreater(len(prompt), 1000)
            text = agent.prompt(self.root)
            self.assertIn("Available subagents", text)
            self.assertIn("You are **[U] Code**", prompt + text)
            self.assertIn("REPORT-ONLY MODE", agent.prompt(self.root, depth=1, agent_name="test", report_only=True))
            ref = agent._load_reference("tool-description-glob.md")
            self.assertIn("glob patterns", ref)


if __name__ == "__main__":
    unittest.main()
