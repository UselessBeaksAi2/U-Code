# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import io
import os
import re
import tempfile
import unittest
from unittest import mock
from urllib.error import URLError

from src.core import commands
from src.core.commands import update_commands
from src.core.runtime import updates

RELEASE = {
    "id": 201,
    "tag_name": "v2.0.0",
    "name": "U-Code 2.0.0",
    "published_at": "2026-12-20T10:00:00Z",
    "draft": False,
    "html_url": "https://github.com/UselessBreaksAi/U-Code/releases/tag/v2.0.0",
    "assets": [
        {
            "name": "U-Code.exe",
            "size": 4096,
            "updated_at": "2026-12-20T10:05:00Z",
            "browser_download_url": "https://example.test/U-Code.exe",
        },
        {
            "name": "U-Code",
            "size": 4096,
            "updated_at": "2026-12-20T10:05:00Z",
            "browser_download_url": "https://example.test/U-Code",
        },
    ],
}


def strip_ansi(text):
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


class BytesResponse:
    def __init__(self, data):
        self.stream = io.BytesIO(data)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        return self.stream.read(size)


class UpdateCommandTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = tmp.name
        patcher = mock.patch.dict(os.environ, {"APPDATA": os.path.join(self.base, "appdata")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.target = os.path.join(self.base, "U-Code.exe")
        with open(self.target, "wb") as file:
            file.write(b"MZ" + b"0" * 2048)

    def run_cmd(self, args=""):
        printed = []

        def fake_print(*parts, **kwargs):
            printed.append(" ".join(str(part) for part in parts))

        with mock.patch("builtins.print", side_effect=fake_print):
            update_commands.run(args)
        return strip_ansi("\n".join(printed))

    def test_source_run_prints_hint(self):
        with mock.patch.object(updates, "target_path", return_value=None):
            text = self.run_cmd()
        self.assertIn("Run /update in the built U-Code.exe", text)
        self.assertIn(updates.RELEASES_PAGE, text)

    def test_no_release(self):
        with mock.patch.object(updates, "target_path", return_value=self.target), \
             mock.patch.object(updates, "fetch_latest", return_value=None):
            text = self.run_cmd()
        self.assertIn("Could not find a release", text)

    def test_update_installs_even_when_release_is_saved(self):
        updates.save_hash(updates.release_hash(RELEASE))
        payload = b"MZ" + b"R" * 4094
        with mock.patch.object(updates, "target_path", return_value=self.target), \
             mock.patch.object(updates, "fetch_latest", return_value=RELEASE), \
             mock.patch.object(updates.urllib.request, "urlopen", return_value=BytesResponse(payload)), \
             mock.patch.object(updates.os, "name", "nt"):
            text = self.run_cmd()
        self.assertIn("Updated to v2.0.0", text)
        with open(self.target, "rb") as file:
            self.assertEqual(file.read(), payload)

    def test_no_asset_for_system(self):
        with mock.patch.object(updates, "target_path", return_value=self.target), \
             mock.patch.object(updates, "fetch_latest", return_value=RELEASE), \
             mock.patch.object(updates, "pick_asset", return_value=None):
            text = self.run_cmd()
        self.assertIn("no file for this system", text)
        self.assertIn("v2.0.0", text)
        self.assertIn(RELEASE["html_url"], text)

    def test_update_downloads_replaces_and_saves_hash(self):
        updates.save_hash("old-hash")
        payload = b"MZ" + b"N" * 4094
        with mock.patch.object(updates, "target_path", return_value=self.target), \
             mock.patch.object(updates, "fetch_latest", return_value=RELEASE), \
             mock.patch.object(updates.urllib.request, "urlopen", return_value=BytesResponse(payload)) as open_url, \
             mock.patch.object(updates.os, "name", "nt"):
            text = self.run_cmd()
        self.assertEqual(open_url.call_args[0][0].full_url, "https://example.test/U-Code.exe")
        self.assertIn("Downloading U-Code.exe (v2.0.0)...", text)
        self.assertIn("Updated to v2.0.0. Restart U-Code to use the new version.", text)
        with open(self.target, "rb") as file:
            self.assertEqual(file.read(), payload)
        self.assertEqual(updates.saved_hash(), updates.release_hash(RELEASE))
        with mock.patch.object(updates, "fetch_latest", return_value=RELEASE):
            self.assertIsNone(updates.check())

    def test_failed_download_shows_error(self):
        updates.save_hash("old-hash")
        with mock.patch.object(updates, "target_path", return_value=self.target), \
             mock.patch.object(updates, "fetch_latest", return_value=RELEASE), \
             mock.patch.object(updates.urllib.request, "urlopen", side_effect=URLError("no net")), \
             mock.patch.object(updates.os, "name", "nt"):
            text = self.run_cmd()
        self.assertIn("Update failed:", text)
        with open(self.target, "rb") as file:
            self.assertTrue(file.read().startswith(b"MZ" + b"0"))
        self.assertEqual(updates.saved_hash(), "old-hash")

    def test_command_registered(self):
        help_text = "\n".join(commands.run("/help"))
        self.assertIn("/update", help_text)
        with mock.patch.object(commands.update_commands, "run") as update_run, mock.patch("builtins.print"):
            self.assertIs(commands.run("/update"), commands.DONE)
        update_run.assert_called_once_with("")


if __name__ == "__main__":
    unittest.main()
