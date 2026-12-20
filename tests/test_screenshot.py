# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import base64
import os
import tempfile
import unittest
from unittest import mock

from src.core.runtime import screenshot


def fake_png(path):
    with open(path, "wb") as file:
        file.write(screenshot.PNG_MAGIC + b"fake-image-data")


class ScreenshotTest(unittest.TestCase):
    def setUp(self):
        screenshot.cleanup()
        self.addCleanup(screenshot.cleanup)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name

    def test_rejects_non_local_urls(self):
        for address in ("https://example.com/", "file:///C:/site/index.html", "http://example.com/", ""):
            result = screenshot.capture(address)
            self.assertEqual(result["shots"], [])
            self.assertIn("local preview address", result["error"])

    def test_no_browser(self):
        with mock.patch.object(screenshot, "find_browser", return_value=None):
            result = screenshot.capture("http://127.0.0.1:8000/")
        self.assertEqual(result["shots"], [])
        self.assertEqual(result["error"], "No Chrome or Edge browser found.")

    def test_find_browser_uses_existing_file(self):
        fake = os.path.join(self.root, "fake-chrome")
        with open(fake, "w", encoding="utf-8") as file:
            file.write("")
        missing = os.path.join(self.root, "missing-chrome")
        with mock.patch.object(screenshot, "_candidate_paths", return_value=[missing, fake]):
            self.assertEqual(screenshot.find_browser(), fake)
        with mock.patch.object(screenshot, "_candidate_paths", return_value=[missing]):
            self.assertIsNone(screenshot.find_browser())

    def _run_writer(self, calls, fail_new=False):
        def fake_run(args, **kwargs):
            calls.append(list(args))
            mode = args[1]
            if fail_new and mode == "--headless=new":
                return mock.Mock(returncode=0)
            for item in args:
                if item.startswith("--screenshot=") and mode in ("--headless=new", "--headless"):
                    fake_png(item.split("=", 1)[1])
            return mock.Mock(returncode=0)
        return fake_run

    def test_capture_saves_three_sizes_and_cleans_old_folder(self):
        calls = []
        with mock.patch.object(screenshot, "find_browser", return_value="chrome"), \
             mock.patch.object(screenshot.subprocess, "run", side_effect=self._run_writer(calls)):
            result = screenshot.capture("http://127.0.0.1:8000/")
        self.assertEqual(result["error"], "")
        self.assertEqual([(shot["width"], shot["height"]) for shot in result["shots"]], [(320, 568), (768, 1024), (1280, 800)])
        for shot in result["shots"]:
            self.assertTrue(os.path.isfile(shot["path"]))
            self.assertEqual(screenshot.read_data(shot["path"]), base64.b64encode(screenshot.PNG_MAGIC + b"fake-image-data").decode("ascii"))
        first = calls[0]
        self.assertEqual(first[0], "chrome")
        self.assertEqual(first[1], "--headless=new")
        self.assertIn("--window-size=320,568", first)
        self.assertTrue(any(item.startswith("--screenshot=") for item in first))
        self.assertTrue(any(item.startswith("--user-data-dir=") for item in first))
        self.assertEqual(first[-1], "http://127.0.0.1:8000/")
        folder = os.path.dirname(result["shots"][0]["path"])
        with mock.patch.object(screenshot, "find_browser", return_value="chrome"), \
             mock.patch.object(screenshot.subprocess, "run", side_effect=self._run_writer([])):
            again = screenshot.capture("http://localhost:9000/", sizes=((320, 568),))
        self.assertEqual(len(again["shots"]), 1)
        self.assertFalse(os.path.exists(folder))
        self.assertTrue(os.path.isdir(os.path.dirname(again["shots"][0]["path"])))

    def test_capture_retries_with_old_headless_flag(self):
        calls = []
        with mock.patch.object(screenshot, "find_browser", return_value="edge"), \
             mock.patch.object(screenshot.subprocess, "run", side_effect=self._run_writer(calls, fail_new=True)):
            result = screenshot.capture("http://127.0.0.1:8000/", sizes=((320, 568),))
        self.assertEqual(result["error"], "")
        self.assertEqual(len(result["shots"]), 1)
        self.assertEqual([call[1] for call in calls], ["--headless=new", "--headless"])

    def test_capture_reports_failure_when_no_file_is_written(self):
        def fake_run(args, **kwargs):
            return mock.Mock(returncode=0)
        with mock.patch.object(screenshot, "find_browser", return_value="chrome"), \
             mock.patch.object(screenshot.subprocess, "run", side_effect=fake_run):
            result = screenshot.capture("http://127.0.0.1:8000/", sizes=((320, 568),))
        self.assertEqual(result["shots"], [])
        self.assertIn("did not save a screenshot", result["error"])

    def test_browser_timeout_stops_early(self):
        calls = []

        def fake_run(args, **kwargs):
            calls.append(list(args))
            raise screenshot.subprocess.TimeoutExpired(args, 5)

        with mock.patch.object(screenshot, "find_browser", return_value="chrome"), \
             mock.patch.object(screenshot.subprocess, "run", side_effect=fake_run):
            result = screenshot.capture("http://127.0.0.1:8000/", sizes=((320, 568), (768, 1024), (1280, 800)))
        self.assertEqual(result["shots"], [])
        self.assertIn("did not save a screenshot", result["error"])
        self.assertEqual(len(calls), 1)

    def test_gallery_lists_images_with_relative_paths(self):
        first = os.path.join(self.root, "shot-320.png")
        second = os.path.join(self.root, "shot-1280.png")
        fake_png(first)
        fake_png(second)
        shots = [
            {"width": 320, "height": 568, "path": first},
            {"width": 1280, "height": 800, "path": second},
        ]
        page = screenshot.gallery(shots)
        self.assertEqual(page, os.path.join(self.root, "gallery.html"))
        with open(page, encoding="utf-8") as file:
            text = file.read()
        self.assertIn('src="shot-320.png"', text)
        self.assertIn('src="shot-1280.png"', text)
        self.assertIn("320 x 568 pixels", text)
        self.assertIn("1280 x 800 pixels", text)
        self.assertEqual(screenshot.last_gallery(), page)
        self.assertEqual(screenshot.gallery([]), "")
        screenshot.cleanup()
        self.assertIsNone(screenshot.last_gallery())

    def test_read_data_missing_file(self):
        self.assertEqual(screenshot.read_data(os.path.join(self.root, "nope.png")), "")


if __name__ == "__main__":
    unittest.main()
