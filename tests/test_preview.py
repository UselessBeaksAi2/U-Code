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
import urllib.error
import urllib.request
from unittest import mock

from src.core import commands
from src.core.commands import preview_commands
from src.core.runtime import polish, preview, sitecheck


def strip_ansi(text):
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


def write(path, text="<h1>Hi</h1>"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        file.write(text)


class PreviewSiteTest(unittest.TestCase):
    def setUp(self):
        preview.stop()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.addCleanup(preview.stop)

    def test_find_site_at_root(self):
        write(os.path.join(self.root, "index.html"))
        info = preview.find_site(self.root)
        self.assertEqual(info["folder"], os.path.abspath(self.root))
        self.assertEqual(info["page"], "index.html")

    def test_find_site_in_subfolder(self):
        write(os.path.join(self.root, "public", "index.html"))
        write(os.path.join(self.root, "notes", "readme.txt"), "x")
        info = preview.find_site(self.root)
        self.assertEqual(info["folder"], os.path.join(os.path.abspath(self.root), "public"))
        self.assertEqual(info["page"], "index.html")

    def test_find_site_prefers_common_folders(self):
        write(os.path.join(self.root, "pages", "index.html"))
        write(os.path.join(self.root, "public", "index.html"))
        info = preview.find_site(self.root)
        self.assertEqual(os.path.basename(info["folder"]), "public")

    def test_find_site_ignores_node_modules_and_dot_folders(self):
        write(os.path.join(self.root, "node_modules", "pkg", "index.html"))
        write(os.path.join(self.root, ".hidden", "index.html"))
        write(os.path.join(self.root, ".next", "server", "index.html"))
        self.assertIsNone(preview.find_site(self.root))

    def test_find_site_finds_built_output(self):
        write(os.path.join(self.root, "src", "App.jsx"), "export default function App() { return null }\n")
        write(os.path.join(self.root, "dist", "index.html"), "<h1>Built</h1>")
        info = preview.find_site(self.root)
        self.assertEqual(info["folder"], os.path.join(os.path.abspath(self.root), "dist"))
        self.assertEqual(info["page"], "index.html")
        self.assertTrue(polish.has_website(self.root))

    def test_dist_only_project_is_previewed_and_checked(self):
        write(os.path.join(self.root, "src", "App.jsx"), "export default function App() { return null }\n")
        write(os.path.join(self.root, "dist", "index.html"), '<h1>Built</h1><img src="nope.png">')
        info = preview.start(self.root)
        self.assertTrue(info["url"].startswith("http://127.0.0.1:"))
        self.assertTrue(info["folder"].endswith("dist"))
        with urllib.request.urlopen(info["url"], timeout=5) as res:
            self.assertIn(b"Built", res.read())
        report = sitecheck.report(self.root)
        self.assertIn("dist/index.html", report)
        self.assertIn("nope.png", report)

    def test_find_site_page_without_index(self):
        write(os.path.join(self.root, "site", "about.html"))
        info = preview.find_site(self.root)
        self.assertEqual(info["page"], "about.html")
        self.assertTrue(info["folder"].endswith("site"))

    def test_find_site_sub_and_errors(self):
        write(os.path.join(self.root, "public", "index.html"))
        self.assertEqual(preview.find_site(self.root, "public")["page"], "index.html")
        with self.assertRaises(preview.PreviewError):
            preview.find_site(self.root, "nope")
        with self.assertRaises(preview.PreviewError):
            preview.find_site(self.root, os.path.join("..", "elsewhere"))
        with mock.patch.object(preview.os.path, "commonpath", side_effect=ValueError("different drives")):
            with self.assertRaises(preview.PreviewError):
                preview.find_site(self.root, "public")
        with tempfile.TemporaryDirectory() as empty:
            with self.assertRaises(preview.PreviewError):
                preview.start(empty)

    def test_server_serves_and_stops(self):
        write(os.path.join(self.root, "index.html"), "<h1>Hello preview</h1>")
        write(os.path.join(self.root, "app.js"), "console.log('hi')")
        self.assertIsNone(preview.url())
        info = preview.start(self.root)
        self.assertTrue(info["url"].startswith("http://127.0.0.1:"))
        self.assertTrue(info["url"].endswith("/"))
        self.assertIsNotNone(preview.url())
        with urllib.request.urlopen(info["url"], timeout=5) as res:
            self.assertEqual(res.status, 200)
            self.assertIn("Hello preview", res.read().decode("utf-8"))
            self.assertEqual(res.headers.get("Cache-Control"), "no-store")
        with urllib.request.urlopen(info["url"] + "app.js", timeout=5) as res:
            self.assertTrue(res.headers.get("Content-Type").startswith("text/javascript"))
        self.assertTrue(preview.stop())
        self.assertIsNone(preview.url())
        self.assertFalse(preview.stop())
        with self.assertRaises(urllib.error.URLError):
            urllib.request.urlopen(info["url"], timeout=2)

    def test_start_reuses_server_for_same_site(self):
        write(os.path.join(self.root, "index.html"))
        first = preview.start(self.root)
        second = preview.start(self.root)
        self.assertEqual(first["url"], second["url"])

    def test_start_moves_to_new_site(self):
        write(os.path.join(self.root, "one", "index.html"))
        first = preview.start(self.root)
        self.assertTrue(first["folder"].endswith("one"))
        write(os.path.join(self.root, "index.html"))
        second = preview.start(self.root)
        self.assertNotEqual(first["url"], second["url"])
        self.assertEqual(second["folder"], os.path.abspath(self.root))
        with self.assertRaises(urllib.error.URLError):
            urllib.request.urlopen(first["url"], timeout=2)

    def test_changed_web_detects_page_asset_edits(self):
        self.assertTrue(preview.changed_web({"index.html": (1, 1)}, {"index.html": (1, 2)}))
        self.assertTrue(preview.changed_web({}, {"style.css": (1, 1)}))
        self.assertTrue(preview.changed_web({"app.js": (1, 1)}, {}))
        self.assertFalse(preview.changed_web({"notes.txt": (1, 1)}, {"notes.txt": (1, 2)}))
        self.assertFalse(preview.changed_web({"index.html": (1, 1)}, {"index.html": (1, 1)}))
        self.assertFalse(preview.changed_web({}, {}))

    def test_page_without_index_gets_its_own_url(self):
        write(os.path.join(self.root, "about.html"), "<p>About page</p>")
        info = preview.start(self.root)
        self.assertTrue(info["url"].endswith("/about.html"))
        with urllib.request.urlopen(info["url"], timeout=5) as res:
            self.assertIn(b"About page", res.read())


class PreviewCommandTest(unittest.TestCase):
    def setUp(self):
        preview.stop()
        self.addCleanup(preview.stop)

    def run_cmd(self, args):
        with mock.patch("builtins.print") as printed:
            preview_commands.run(args)
        text = "\n".join(str(call.args[0]) for call in printed.call_args_list if call.args)
        return strip_ansi(text)

    def test_start_opens_browser(self):
        info = {"url": "http://127.0.0.1:9999/", "folder": "C:/site", "page": "index.html"}
        with mock.patch.object(preview, "start", return_value=info) as start, \
             mock.patch.object(preview, "open_browser", return_value=True) as opened:
            text = self.run_cmd("public")
        start.assert_called_once_with(os.getcwd(), "public")
        opened.assert_called_once_with("http://127.0.0.1:9999/")
        self.assertIn("Preview server: http://127.0.0.1:9999/", text)
        self.assertIn("Serving C:/site", text)
        self.assertNotIn("Could not open a browser", text)

    def test_start_without_browser(self):
        info = {"url": "http://127.0.0.1:9999/", "folder": "C:/site", "page": "index.html"}
        with mock.patch.object(preview, "start", return_value=info) as start, \
             mock.patch.object(preview, "open_browser", return_value=False):
            text = self.run_cmd("")
        start.assert_called_once_with(os.getcwd(), None)
        self.assertIn("Could not open a browser", text)
        self.assertIn("http://127.0.0.1:9999/", text)

    def test_start_error(self):
        with mock.patch.object(preview, "start", side_effect=preview.PreviewError("No HTML page found.")):
            text = self.run_cmd("")
        self.assertIn("No HTML page found.", text)

    def test_stop(self):
        with mock.patch.object(preview, "stop", return_value=True):
            self.assertIn("Preview server stopped.", self.run_cmd("stop"))
        with mock.patch.object(preview, "stop", return_value=False):
            self.assertIn("No preview server is running.", self.run_cmd("stop"))

    def test_shots_command_opens_gallery(self):
        target = os.path.join(tempfile.gettempdir(), "ucode-shots-test", "gallery.html")
        with mock.patch.object(preview_commands.screenshot, "last_gallery", return_value=target), \
             mock.patch.object(preview, "open_browser", return_value=True) as opened:
            text = self.run_cmd("shots")
        self.assertIn("Screenshots:", text)
        self.assertIn(target, text)
        self.assertTrue(opened.call_args[0][0].startswith("file:///"))
        self.assertTrue(opened.call_args[0][0].endswith("/gallery.html"))
        self.assertNotIn("Could not open a browser", text)

    def test_shots_command_without_gallery(self):
        with mock.patch.object(preview_commands.screenshot, "last_gallery", return_value=None):
            text = self.run_cmd("shots")
        self.assertIn("No screenshots yet", text)

    def test_command_registered(self):
        with mock.patch.object(commands.preview_commands, "run") as preview_run:
            self.assertIs(commands.run("/preview"), commands.DONE)
            self.assertIs(commands.run("/preview stop"), commands.DONE)
        self.assertEqual(preview_run.call_args_list[0][0], ("",))
        self.assertEqual(preview_run.call_args_list[1][0], ("stop",))
        help_text = "\n".join(commands.run("/help"))
        self.assertIn("/preview", help_text)
        self.assertIn("127.0.0.1", help_text)


if __name__ == "__main__":
    unittest.main()
