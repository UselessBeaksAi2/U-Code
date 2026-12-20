# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import io
import json
import os
import re
import tempfile
import unittest
import urllib.error
import urllib.parse
from unittest import mock

from src.core.commands import skill_commands
from src.core.runtime import tools

HOME = skill_commands.HOME_URL
SEARCH = skill_commands.SEARCH_URL
RAW_PREFIX = "https://raw.githubusercontent.com/"
TREE_PREFIX = "https://api.github.com/repos/"

TREE = {
    "tree": [
        {"path": "README.md", "type": "blob", "size": 10},
        {"path": "skills/alpha/SKILL.md", "type": "blob", "size": 70},
        {"path": "skills/alpha/references/guide.md", "type": "blob", "size": 12},
        {"path": "skills/beta/SKILL.md", "type": "blob", "size": 40},
        {"path": "skills/nested/deep/gamma/SKILL.md", "type": "blob", "size": 30},
        {"path": "skills/tools/omega-skill/SKILL.md", "type": "blob", "size": 40},
        {"path": "skills/big/SKILL.md", "type": "blob", "size": 5, "extra": True},
        {"path": "skills/big/blob.bin", "type": "blob", "size": 10 * 1024 * 1024},
        {"path": "skills/symlink", "type": "commit", "size": 0},
    ]
}

RAW = {
    ("acme/skills", "skills/alpha/SKILL.md"): b"---\nname: alpha\ndescription: \"Alpha helper for tests\"\n---\n\n# Alpha\n",
    ("acme/skills", "skills/alpha/references/guide.md"): b"Guide body.\n",
    ("acme/skills", "skills/beta/SKILL.md"): b"---\nname: Beta Tool\n---\n\nBeta\n",
    ("acme/skills", "skills/nested/deep/gamma/SKILL.md"): b"---\nname: gamma\n---\n\nGamma\n",
    ("acme/skills", "skills/tools/omega-skill/SKILL.md"): b"---\nname: omega\ndescription: >\n  Found by\n  frontmatter name\n---\n\nOmega\n",
    ("acme/skills", "skills/big/SKILL.md"): b"---\nname: big\ndescription: >\n  Big skill\n---\n\nBig\n",
}

POPULAR_SKILLS = [
    {"source": "acme/skills", "skillId": "alpha", "name": "alpha", "installs": 1500000},
    {"source": "acme/skills", "skillId": "beta", "name": "Beta Tool", "installs": 420},
    {"source": "mintlify.com", "skillId": "mintlify", "name": "mintlify", "installs": 99},
]


def popular_page(skills=None):
    chunk = '53:["$","$L61",null,{"initialSkills":' + json.dumps(skills or POPULAR_SKILLS, separators=(",", ":")) + ',"x":1}'
    return "<html><body><script>self.__next_f.push([1," + json.dumps(chunk) + "])</script></body></html>"


class FakeWeb:
    def __init__(self, fail=False):
        self.fail = fail
        self.requests = []
        self.page = popular_page()
        self.search = {
            "react": {"skills": [
                {"id": "acme/skills/alpha", "source": "acme/skills", "skillId": "alpha", "name": "alpha", "installs": 10},
                {"id": "acme/skills/beta", "source": "acme/skills", "skillId": "beta", "name": "beta", "installs": 2},
            ]},
            "omega": {"skills": [
                {"id": "acme/skills/omega", "source": "acme/skills", "skillId": "omega", "name": "omega", "installs": 5},
            ]},
            "missing": {"skills": [
                {"id": "acme/skills/missing", "source": "acme/skills", "skillId": "missing", "name": "missing", "installs": 3},
            ]},
            "ghost": {"skills": [
                {"id": "ghost/repo/phantom", "source": "ghost/repo", "skillId": "phantom", "name": "phantom", "installs": 1},
            ]},
            "big": {"skills": [
                {"id": "acme/skills/big", "source": "acme/skills", "skillId": "big", "name": "big", "installs": 1},
            ]},
        }
        self.trees = {"acme/skills": TREE}
        self.raw = RAW

    def __call__(self, req, timeout=None):
        url = req.full_url
        self.requests.append(url)
        if self.fail:
            raise OSError("offline")
        if url == HOME:
            return io.BytesIO(self.page.encode("utf-8"))
        if url.startswith(SEARCH):
            query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get("q", [""])[0]
            return io.BytesIO(json.dumps(self.search.get(query, {"skills": []})).encode("utf-8"))
        if url.startswith(TREE_PREFIX):
            source = url[len(TREE_PREFIX):].split("/git/trees/", 1)[0]
            if source not in self.trees:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            return io.BytesIO(json.dumps(self.trees[source]).encode("utf-8"))
        if url.startswith(RAW_PREFIX):
            source, _, path = url[len(RAW_PREFIX):].partition("/HEAD/")
            key = (source, urllib.parse.unquote(path))
            if key not in self.raw:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            return io.BytesIO(self.raw[key])
        raise AssertionError("Unexpected request: " + url)


class SkillCommandsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = tmp.name
        self.appdata = os.path.join(self.base, "appdata")
        self.bundled = os.path.join(self.base, "bundled")
        os.makedirs(self.bundled)
        env = mock.patch.dict(os.environ, {"APPDATA": self.appdata})
        env.start()
        self.addCleanup(env.stop)
        self.bundled_patch = mock.patch.object(tools, "SKILLS_DIR", self.bundled)
        self.bundled_patch.start()
        self.addCleanup(self.bundled_patch.stop)

    def user_dir(self, *parts):
        return os.path.join(self.appdata, "U-Code", "skills", *parts)

    def run_skills(self, args, answers=(), web=None):
        web = web or FakeWeb()
        answer_iter = iter(answers)
        printed = []

        def fake_print(*parts, **kwargs):
            printed.append(" ".join(str(part) for part in parts))

        def fake_input(prompt=""):
            if prompt:
                printed.append(prompt)
            try:
                return next(answer_iter)
            except StopIteration:
                raise EOFError

        with mock.patch.object(skill_commands.urllib.request, "urlopen", side_effect=web), \
             mock.patch("builtins.input", side_effect=fake_input), \
             mock.patch("builtins.print", side_effect=fake_print):
            skill_commands.run(args)
        text = re.sub(r"\x1b\[[0-9;]*m", "", "\n".join(printed))
        return text, web

    def test_popular_page_install_and_files(self):
        text, web = self.run_skills("", answers=["1", "y", "q"])
        self.assertIn("Popular skills on skills.sh: page 1/1 (3 skills)", text)
        self.assertIn("alpha", text)
        self.assertIn("acme/skills", text)
        self.assertIn("1.5M installs", text)
        self.assertIn("Skill:    alpha", text)
        self.assertIn("Page:     https://skills.sh/acme/skills/alpha", text)
        self.assertIn("About:    Alpha helper for tests", text)
        self.assertIn("Install alpha from acme/skills? (y/N):", text)
        self.assertIn("Installed alpha into " + self.user_dir("alpha"), text)
        skill_file = self.user_dir("alpha", "SKILL.md")
        self.assertTrue(os.path.isfile(skill_file))
        with open(skill_file, encoding="utf-8") as file:
            self.assertIn("# Alpha", file.read())
        self.assertTrue(os.path.isfile(self.user_dir("alpha", "references", "guide.md")))
        self.assertFalse(os.path.exists(self.user_dir("alpha", "README.md")))
        self.assertFalse(any("README.md" in url for url in web.requests))
        self.assertIn("- alpha: Alpha helper for tests", tools.run("skill", {}, self.base))
        self.assertIn("# Alpha", tools.run("skill", {"name": "alpha"}, self.base))
        self.assertTrue(os.path.isfile(self.user_dir("alpha", "SKILL.md")))

    def test_decline_install(self):
        text, web = self.run_skills("", answers=["1", "n", "q"])
        self.assertIn("Skill:    alpha", text)
        self.assertIn("About:    Alpha helper for tests", text)
        self.assertIn("Install alpha from acme/skills? (y/N):", text)
        self.assertIn("Not installed.", text)
        self.assertFalse(os.path.exists(self.user_dir("alpha")))
        self.assertFalse(any("references/guide.md" in url for url in web.requests))

    def test_slug_shown_when_display_name_differs(self):
        text, web = self.run_skills("", answers=["2", "n", "q"])
        self.assertIn("Skill:    Beta Tool", text)
        self.assertIn("Slug:     beta", text)
        self.assertIn("Install Beta Tool from acme/skills? (y/N):", text)
        self.assertIn("Not installed.", text)
        self.assertNotIn("About:", text)
        self.assertFalse(os.path.exists(self.user_dir("beta")))

    def test_bad_number_installed_list_and_quit(self):
        text, web = self.run_skills("", answers=["9", "installed", "", "q"])
        self.assertIn("Pick a number from 1 to 3.", text)
        self.assertIn("Installed skills:", text)
        self.assertIn("  none", text)
        self.assertNotIn("Install alpha", text)

    def test_search_then_all_returns_to_popular(self):
        text, web = self.run_skills("", answers=["s react", "all", "q"])
        self.assertIn('skills.sh search "react": page 1/1 (2 matches)', text)
        self.assertIn("Popular skills on skills.sh", text)
        self.assertEqual(sum(1 for url in web.requests if url == HOME), 2)
        self.assertTrue(any(url.startswith(SEARCH) and "q=react" in url for url in web.requests))

    def test_search_arg_and_no_results(self):
        text, web = self.run_skills("search zzz", answers=["q"])
        self.assertIn('No skills found for "zzz". Try fewer words.', text)
        self.assertTrue(any(url.startswith(SEARCH) and "q=zzz" in url for url in web.requests))
        text, _ = self.run_skills("zzz")
        self.assertIn('No skills found for "zzz". Try fewer words.', text)

    def test_well_known_source_not_installed(self):
        text, web = self.run_skills("", answers=["3", "q"])
        self.assertIn("Page:     https://skills.sh/site/mintlify.com/mintlify", text)
        self.assertIn("hosted on mintlify.com, not GitHub", text)
        self.assertIn("Open https://skills.sh/site/mintlify.com/mintlify for its install command.", text)
        self.assertFalse(any(url.startswith(TREE_PREFIX) for url in web.requests))
        self.assertFalse(any(url.startswith(RAW_PREFIX) for url in web.requests))

    def test_already_installed_marked_and_skips_prompt(self):
        os.makedirs(self.user_dir("alpha"))
        with open(self.user_dir("alpha", "SKILL.md"), "w", encoding="utf-8") as file:
            file.write("---\nname: alpha\n---\n")
        text, web = self.run_skills("", answers=["1", "q"])
        self.assertIn("(installed)", text)
        self.assertIn("alpha is already installed", text)
        self.assertNotIn("Install alpha", text)
        self.assertFalse(any(url.startswith(TREE_PREFIX) for url in web.requests))

    def test_install_by_id_command_nested_folder(self):
        text, web = self.run_skills("install acme/skills/gamma", answers=["y"])
        self.assertIn("Installed gamma into " + self.user_dir("gamma"), text)
        self.assertTrue(os.path.isfile(self.user_dir("gamma", "SKILL.md")))
        self.assertFalse(os.path.exists(self.user_dir("gamma", "skills", "nested")))
        self.assertEqual(sum(1 for url in web.requests if url.startswith(TREE_PREFIX)), 1)

    def test_install_by_id_unknown_installs(self):
        text, web = self.run_skills("install acme/skills/beta", answers=["y"])
        self.assertIn("Installs: unknown", text)
        self.assertIn("Page:     https://skills.sh/acme/skills/beta", text)
        self.assertNotIn("About:", text)
        self.assertIn("Installed beta into " + self.user_dir("beta"), text)
        self.assertEqual(sum(1 for url in web.requests if url.startswith(TREE_PREFIX)), 1)

    def test_install_by_id_usage(self):
        text, web = self.run_skills("install nope")
        self.assertIn("Usage: /skills install <owner>/<repo>/<skill>", text)
        self.assertIn("Example: /skills install vercel-labs/skills/find-skills", text)
        self.assertEqual(web.requests, [])
        text, _ = self.run_skills("install")
        self.assertIn("Usage: /skills install <owner>/<repo>/<skill>", text)
        text, _ = self.run_skills("add")
        self.assertIn("Usage: /skills install <owner>/<repo>/<skill>", text)

    def test_short_search_is_rejected(self):
        text, web = self.run_skills("search a")
        self.assertIn("Type at least 2 characters to search.", text)
        self.assertEqual(web.requests, [])
        text, web = self.run_skills("", answers=["s a", "q"])
        self.assertIn("Type at least 2 characters to search.", text)
        self.assertIn("Popular skills on skills.sh", text)
        self.assertFalse(any(url.startswith(SEARCH) for url in web.requests))

    def test_frontmatter_name_match(self):
        text, _ = self.run_skills("search omega", answers=["1", "y", "q"])
        self.assertIn('skills.sh search "omega": page 1/1 (1 match)', text)
        self.assertIn("Installed omega into " + self.user_dir("omega"), text)
        self.assertTrue(os.path.isfile(self.user_dir("omega", "SKILL.md")))
        listing = tools.run("skill", {}, self.base)
        self.assertIn("- omega: Found by frontmatter name", listing)

    def test_missing_skill_and_github_error(self):
        text, _ = self.run_skills("search missing", answers=["1", "y"])
        self.assertIn("Could not read missing from GitHub: could not find missing in acme/skills", text)
        text, _ = self.run_skills("search ghost", answers=["1", "y"])
        self.assertIn("Could not read phantom from GitHub: HTTP 404", text)
        self.assertFalse(os.path.exists(self.user_dir("missing")))
        self.assertFalse(os.path.exists(self.user_dir("phantom")))

    def test_large_file_skipped(self):
        text, _ = self.run_skills("search big", answers=["1", "y", "q"])
        self.assertIn("Installed big into " + self.user_dir("big"), text)
        self.assertTrue(os.path.isfile(self.user_dir("big", "SKILL.md")))
        self.assertFalse(os.path.exists(self.user_dir("big", "blob.bin")))

    def test_file_limits(self):
        with mock.patch.object(skill_commands, "MAX_FILES", 1):
            text, _ = self.run_skills("install acme/skills/alpha", answers=["y"])
        self.assertIn("Could not install alpha: this skill has too many files (2)", text)
        self.assertFalse(os.path.exists(self.user_dir("alpha")))
        with mock.patch.object(skill_commands, "MAX_TOTAL_BYTES", 10):
            text, _ = self.run_skills("install acme/skills/alpha", answers=["y"])
        self.assertIn("Could not install alpha: this skill is too large to install", text)
        self.assertFalse(os.path.exists(self.user_dir("alpha")))

    def test_unwritable_skills_folder(self):
        os.makedirs(self.appdata)
        with open(os.path.join(self.appdata, "U-Code"), "w", encoding="utf-8") as file:
            file.write("not a folder")
        text, _ = self.run_skills("install acme/skills/alpha", answers=["y"])
        self.assertIn("Could not install alpha: could not save the skill:", text)

    def test_popular_and_search_failures(self):
        text, _ = self.run_skills("", web=FakeWeb(fail=True))
        self.assertIn("Could not load skills from skills.sh: offline", text)
        self.assertIn("/skills search <words>", text)
        text, _ = self.run_skills("search react", web=FakeWeb(fail=True))
        self.assertIn("Could not search skills.sh: offline", text)

    def test_installed_listing_with_descriptions(self):
        os.makedirs(self.user_dir("alpha"))
        with open(self.user_dir("alpha", "SKILL.md"), "w", encoding="utf-8") as file:
            file.write("---\nname: alpha\ndescription: >\n  Helps with\n  alpha work\n---\n")
        text, web = self.run_skills("installed")
        self.assertIn("Installed skills:", text)
        self.assertIn("alpha", text)
        self.assertIn("Helps with alpha work", text)
        self.assertEqual(web.requests, [])

    def test_parse_popular_fallback_links(self):
        page = (
            '<a href="/trending"><h3>nav</h3></a>'
            '<a href="/acme/skills/alpha"><h3>alpha</h3><p>acme/skills</p></a>'
            '<a href="/acme/skills/beta"><h3>beta</h3></a>'
            '<a href="/acme/skills/alpha"><h3>alpha</h3></a>'
        )
        items = skill_commands.parse_popular(page)
        self.assertEqual([item["id"] for item in items], ["acme/skills/alpha", "acme/skills/beta"])
        self.assertEqual(items[0]["installs"], 0)


if __name__ == "__main__":
    unittest.main()
