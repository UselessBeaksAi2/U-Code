# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import hashlib
import http.client
import io
import json
import os
import tempfile
import unittest
import zipfile
from datetime import datetime, timezone
from unittest import mock
from urllib.error import URLError

import ucode
from src.core.runtime import updates

RELEASE = {
    "id": 101,
    "tag_name": "v1.2.0",
    "name": "U-Code 1.2.0",
    "published_at": "2026-12-01T10:00:00Z",
    "draft": False,
    "prerelease": False,
    "body": "notes",
    "assets": [
        {"name": "U-Code.exe", "size": 1024, "updated_at": "2026-12-01T10:05:00Z"},
    ],
}

OTHER = dict(RELEASE, id=102, tag_name="v1.3.0", published_at="2026-12-10T10:00:00Z")


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


class UpdatesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.appdata = tmp.name
        patcher = mock.patch.dict(os.environ, {"APPDATA": self.appdata})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_hash_path_and_releases_url(self):
        expected = os.path.join(self.appdata, "U-Code", "latest_hash")
        self.assertEqual(updates.hash_path(), expected)
        self.assertEqual(
            updates.RELEASES_API,
            "https://api.github.com/repos/UselessBreaksAi/U-Code/releases?per_page=1",
        )
        self.assertIn("/UselessBreaksAi/U-Code/releases", updates.RELEASES_PAGE)

    def test_release_hash_changes_with_release(self):
        first = updates.release_hash(RELEASE)
        self.assertEqual(len(first), 64)
        int(first, 16)
        self.assertEqual(updates.release_hash(dict(RELEASE)), first)
        self.assertEqual(updates.release_hash(dict(RELEASE, body="new notes")), first)
        self.assertNotEqual(updates.release_hash(OTHER), first)
        changed_asset = dict(
            RELEASE,
            assets=[{"name": "U-Code.exe", "size": 2048, "updated_at": "2026-12-01T10:05:00Z"}],
        )
        self.assertNotEqual(updates.release_hash(changed_asset), first)

    def test_fetch_latest_list_and_dict(self):
        with mock.patch.object(updates.urllib.request, "urlopen", return_value=FakeResponse([RELEASE])) as open_url:
            self.assertEqual(updates.fetch_latest(), RELEASE)
        request = open_url.call_args[0][0]
        self.assertEqual(request.full_url, updates.RELEASES_API)
        self.assertEqual(request.get_header("User-agent"), "U-Code")
        with mock.patch.object(updates.urllib.request, "urlopen", return_value=FakeResponse(RELEASE)):
            self.assertEqual(updates.fetch_latest(), RELEASE)
        draft = dict(RELEASE, draft=True)
        with mock.patch.object(updates.urllib.request, "urlopen", return_value=FakeResponse([draft, OTHER])):
            self.assertEqual(updates.fetch_latest(), OTHER)
        for payload in ([], [draft], None, "text"):
            with mock.patch.object(updates.urllib.request, "urlopen", return_value=FakeResponse(payload)):
                self.assertIsNone(updates.fetch_latest())
        with mock.patch.object(updates.urllib.request, "urlopen", side_effect=URLError("down")):
            self.assertIsNone(updates.fetch_latest())
        with mock.patch.object(updates.urllib.request, "urlopen", side_effect=ValueError("bad")):
            self.assertIsNone(updates.fetch_latest())
        with mock.patch.object(updates.urllib.request, "urlopen", side_effect=http.client.IncompleteRead(b"")):
            self.assertIsNone(updates.fetch_latest())

    def test_first_check_saves_hash_without_message(self):
        with mock.patch.object(updates, "fetch_latest", return_value=RELEASE):
            self.assertIsNone(updates.check())
        with open(updates.hash_path(), encoding="utf-8") as file:
            self.assertEqual(file.read().strip(), updates.release_hash(RELEASE))

    def test_same_hash_no_message(self):
        updates.save_hash(updates.release_hash(RELEASE))
        with mock.patch.object(updates, "fetch_latest", return_value=RELEASE):
            self.assertIsNone(updates.check())

    def test_new_release_shows_message_until_updated(self):
        updates.save_hash(updates.release_hash(RELEASE))
        with mock.patch.object(updates, "fetch_latest", return_value=OTHER):
            self.assertEqual(updates.check(), updates.MESSAGE)
            self.assertEqual(updates.check(), updates.MESSAGE)
        self.assertIn("update", updates.MESSAGE.lower())
        self.assertIn("Please run /update", updates.MESSAGE)
        self.assertEqual(updates.saved_hash(), updates.release_hash(RELEASE))
        updates.save_hash(updates.release_hash(OTHER))
        with mock.patch.object(updates, "fetch_latest", return_value=OTHER):
            self.assertIsNone(updates.check())

    def test_first_run_old_program_shows_message(self):
        target = os.path.join(self.appdata, "U-Code.exe")
        with open(target, "wb") as file:
            file.write(b"MZ")
        stamp = datetime(2026, 11, 1, tzinfo=timezone.utc).timestamp()
        os.utime(target, (stamp, stamp))
        with mock.patch.object(updates, "target_path", return_value=target), \
             mock.patch.object(updates, "fetch_latest", return_value=RELEASE):
            self.assertEqual(updates.check(), updates.MESSAGE)
        self.assertFalse(os.path.exists(updates.hash_path()))

    def test_first_run_new_program_saves_hash_silently(self):
        target = os.path.join(self.appdata, "U-Code.exe")
        with open(target, "wb") as file:
            file.write(b"MZ")
        stamp = datetime(2026, 12, 2, tzinfo=timezone.utc).timestamp()
        os.utime(target, (stamp, stamp))
        with mock.patch.object(updates, "target_path", return_value=target), \
             mock.patch.object(updates, "fetch_latest", return_value=RELEASE):
            self.assertIsNone(updates.check())
        self.assertEqual(updates.saved_hash(), updates.release_hash(RELEASE))

    def test_first_run_bad_published_stamp_saves_hash_silently(self):
        target = os.path.join(self.appdata, "U-Code.exe")
        with open(target, "wb") as file:
            file.write(b"MZ")
        stamp = datetime(2026, 11, 1, tzinfo=timezone.utc).timestamp()
        os.utime(target, (stamp, stamp))
        release = dict(RELEASE, published_at="not a date")
        with mock.patch.object(updates, "target_path", return_value=target), \
             mock.patch.object(updates, "fetch_latest", return_value=release):
            self.assertIsNone(updates.check())
        self.assertEqual(updates.saved_hash(), updates.release_hash(release))

    def test_bad_saved_hash_shows_message(self):
        updates.save_hash("old-hash")
        with mock.patch.object(updates, "fetch_latest", return_value=RELEASE):
            self.assertEqual(updates.check(), updates.MESSAGE)

    def test_no_release_writes_no_hash_file(self):
        with mock.patch.object(updates, "fetch_latest", return_value=None):
            self.assertIsNone(updates.check())
        self.assertFalse(os.path.exists(updates.hash_path()))

    def test_mismatch_does_not_change_saved_hash(self):
        updates.save_hash(updates.release_hash(RELEASE))
        with mock.patch.object(updates, "fetch_latest", return_value=OTHER):
            self.assertEqual(updates.check(), updates.MESSAGE)
        self.assertEqual(updates.saved_hash(), updates.release_hash(RELEASE))

    def test_release_hash_handles_odd_asset_fields(self):
        release = dict(RELEASE, assets=[{"name": "a"}, {"name": "b", "size": None}, "junk"])
        self.assertEqual(len(updates.release_hash(release)), 64)
        self.assertEqual(len(updates.release_hash(dict(RELEASE, assets="oops"))), 64)
        self.assertEqual(updates.release_hash(None), "")

    def test_check_returns_none_on_bad_payload(self):
        with mock.patch.object(updates, "fetch_latest", side_effect=TypeError("bad")):
            self.assertIsNone(updates.check())
        with mock.patch.object(updates, "fetch_latest", return_value=RELEASE), \
             mock.patch.object(updates, "release_hash", side_effect=TypeError("bad")):
            self.assertIsNone(updates.check())


class BytesResponse:
    def __init__(self, data):
        self.stream = io.BytesIO(data)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        return self.stream.read(size)


class InstallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = tmp.name
        patcher = mock.patch.dict(os.environ, {"APPDATA": os.path.join(self.base, "appdata")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def make_target(self, name="U-Code.exe", content=None):
        path = os.path.join(self.base, name)
        if content is None:
            content = b"MZ" + b"0" * 2048
        with open(path, "wb") as file:
            file.write(content)
        return path

    def test_pick_asset_windows_and_unix(self):
        release = {"assets": [
            {"name": "U-Code", "browser_download_url": "https://x/u"},
            {"name": "U-Code.exe", "browser_download_url": "https://x/w"},
            {"name": "source.zip", "browser_download_url": "https://x/s"},
        ]}
        self.assertEqual(updates.pick_asset(release, windows=True)["name"], "U-Code.exe")
        self.assertEqual(updates.pick_asset(release, windows=False)["name"], "U-Code")
        self.assertIsNone(updates.pick_asset({"assets": []}))
        unix_only = {"assets": [{"name": "U-Code", "browser_download_url": "https://x/u"}]}
        self.assertIsNone(updates.pick_asset(unix_only, windows=True))
        any_exe = {"assets": [{"name": "ucode-win.exe", "browser_download_url": "https://x/w"}]}
        self.assertEqual(updates.pick_asset(any_exe, windows=True)["name"], "ucode-win.exe")
        only_zip = {"assets": [{"name": "source.zip", "browser_download_url": "https://x/s"}, {"name": "U-Code.exe", "browser_download_url": "https://x/w"}]}
        self.assertIsNone(updates.pick_asset(only_zip, windows=False))
        checksums = {"assets": [
            {"name": "U-Code.exe", "browser_download_url": "https://x/w"},
            {"name": "SHA256SUMS.txt", "browser_download_url": "https://x/t"},
            {"name": "U-Code-macos.tar.gz", "browser_download_url": "https://x/g"},
        ]}
        self.assertIsNone(updates.pick_asset(checksums, windows=False))
        named_linux = {"assets": [
            {"name": "U-Code-linux", "browser_download_url": "https://x/l"},
            {"name": "SHA256SUMS.txt", "browser_download_url": "https://x/t"},
        ]}
        self.assertEqual(updates.pick_asset(named_linux, windows=False)["name"], "U-Code-linux")
        no_url = {"assets": [{"name": "U-Code.exe"}]}
        self.assertIsNone(updates.pick_asset(no_url, windows=True))

    def test_target_path(self):
        self.assertIsNone(updates.target_path())
        exe = os.path.join(self.base, "U-Code.exe")
        with mock.patch.object(updates.sys, "frozen", True, create=True), \
             mock.patch.object(updates.sys, "executable", exe):
            self.assertEqual(updates.target_path(), exe)
        archive = os.path.join(self.base, "U-Code")
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("__main__.py", "pass")
        with mock.patch.object(updates.tools, "ROOT_DIR", archive):
            self.assertEqual(updates.target_path(), os.path.abspath(archive))

    def test_install_replaces_exe(self):
        target = self.make_target()
        release = {"assets": [{"name": "U-Code.exe", "browser_download_url": "https://example.test/U-Code.exe"}]}
        payload = b"MZ" + b"N" * 3000
        with mock.patch.object(updates.urllib.request, "urlopen", return_value=BytesResponse(payload)) as open_url:
            name = updates.install(release, target=target, windows=True)
        self.assertEqual(name, "U-Code.exe")
        self.assertEqual(open_url.call_args[0][0].full_url, "https://example.test/U-Code.exe")
        with open(target, "rb") as file:
            self.assertEqual(file.read(), payload)
        for leftover in (target + ".new", target + ".old"):
            self.assertFalse(os.path.exists(leftover))

    def test_install_zipapp_target(self):
        target = self.make_target(name="U-Code", content=b"#!/usr/bin/env python3\nPKOLD")
        release = {"assets": [{"name": "U-Code", "browser_download_url": "https://example.test/U-Code"}]}
        payload = b"#!/usr/bin/env python3\n" + b"PK" + b"N" * 2000
        with mock.patch.object(updates.urllib.request, "urlopen", return_value=BytesResponse(payload)):
            name = updates.install(release, target=target, windows=False)
        self.assertEqual(name, "U-Code")
        with open(target, "rb") as file:
            self.assertEqual(file.read(), payload)

    def test_install_keeps_old_file_on_bad_download(self):
        target = self.make_target()
        with open(target, "rb") as file:
            old = file.read()
        release = {"assets": [{"name": "U-Code.exe", "browser_download_url": "https://example.test/U-Code.exe"}]}
        bad_payloads = [
            BytesResponse(b"not a program" * 200),
            BytesResponse(b"MZ" + b"x" * 10),
        ]
        for response in bad_payloads:
            with mock.patch.object(updates.urllib.request, "urlopen", return_value=response):
                with self.assertRaises(updates.UpdateError):
                    updates.install(release, target=target, windows=True)
            with open(target, "rb") as file:
                self.assertEqual(file.read(), old)
            self.assertFalse(os.path.exists(target + ".new"))
        with mock.patch.object(updates.urllib.request, "urlopen", side_effect=URLError("down")):
            with self.assertRaises(updates.UpdateError):
                updates.install(release, target=target, windows=True)
        with mock.patch.object(updates.urllib.request, "urlopen", side_effect=http.client.IncompleteRead(b"MZ")):
            with self.assertRaises(updates.UpdateError):
                updates.install(release, target=target, windows=True)
        with open(target, "rb") as file:
            self.assertEqual(file.read(), old)
        self.assertFalse(os.path.exists(target + ".new"))

    def test_install_checks_size_and_digest(self):
        target = self.make_target()
        with open(target, "rb") as file:
            old = file.read()
        payload = b"MZ" + b"D" * 3000
        good_digest = "sha256:" + hashlib.sha256(payload).hexdigest()
        cases = [
            {"name": "U-Code.exe", "browser_download_url": "https://x/w", "size": 9999},
            {"name": "U-Code.exe", "browser_download_url": "https://x/w", "size": len(payload), "digest": "sha256:" + "0" * 64},
        ]
        for asset in cases:
            with mock.patch.object(updates.urllib.request, "urlopen", return_value=BytesResponse(payload)):
                with self.assertRaises(updates.UpdateError):
                    updates.install({"assets": [asset]}, target=target, windows=True)
            with open(target, "rb") as file:
                self.assertEqual(file.read(), old)
            self.assertFalse(os.path.exists(target + ".new"))
        asset = {"name": "U-Code.exe", "browser_download_url": "https://x/w", "size": len(payload), "digest": good_digest}
        with mock.patch.object(updates.urllib.request, "urlopen", return_value=BytesResponse(payload)):
            updates.install({"assets": [asset]}, target=target, windows=True)
        with open(target, "rb") as file:
            self.assertEqual(file.read(), payload)

    def test_install_without_asset_or_target(self):
        release = {"assets": [{"name": "U-Code.exe", "browser_download_url": "https://x/w"}]}
        with mock.patch.object(updates, "target_path", return_value=None):
            with self.assertRaises(updates.UpdateError):
                updates.install(release)
        target = self.make_target()
        with self.assertRaises(updates.UpdateError):
            updates.install({"assets": []}, target=target, windows=True)

    def test_swap_rolls_back_when_replace_fails(self):
        target = self.make_target(content=b"OLD")
        downloaded = os.path.join(self.base, "new.tmp")
        with open(downloaded, "wb") as file:
            file.write(b"NEW")
        real = os.replace
        calls = []

        def fake(src, dst):
            calls.append((src, dst))
            if len(calls) == 2:
                raise OSError("locked")
            return real(src, dst)

        with mock.patch.object(updates.os, "replace", side_effect=fake):
            with self.assertRaises(updates.UpdateError):
                updates.swap_file(target, downloaded)
        with open(target, "rb") as file:
            self.assertEqual(file.read(), b"OLD")
        self.assertEqual(len(calls), 3)

    def test_cleanup_old_removes_backup(self):
        target = self.make_target()
        backup = target + ".old"
        with open(backup, "wb") as file:
            file.write(b"old")
        with mock.patch.object(updates, "target_path", return_value=target):
            updates.cleanup_old()
        self.assertFalse(os.path.exists(backup))


class StartupInfoTest(unittest.TestCase):
    def test_returns_version_and_notice(self):
        with mock.patch.object(ucode, "fetch_version", return_value="1.2.3"), \
             mock.patch.object(ucode.updates, "check", return_value=updates.MESSAGE):
            self.assertEqual(ucode.startup_info(), ("1.2.3", updates.MESSAGE))

    def test_failures_are_safe(self):
        with mock.patch.object(ucode, "fetch_version", side_effect=RuntimeError("x")), \
             mock.patch.object(ucode.updates, "check", side_effect=RuntimeError("y")):
            self.assertEqual(ucode.startup_info(), ("unavailable", None))


if __name__ == "__main__":
    unittest.main()
