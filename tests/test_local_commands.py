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
import shutil
import struct
import tempfile
import unittest
import urllib.error
import zipfile
from unittest import mock

from src.core import providers
from src.core.app import config, errors
from src.core.commands import local_commands
from src.core.local import hf as local_hf, runtime as local_runtime, system as local_system

GB = 1024 ** 3
MB = 1024 ** 2


def plain(text):
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


class FakeResponse:
    def __init__(self, data, length=None, fail_after=None):
        self.stream = io.BytesIO(data)
        self.headers = {"Content-Length": str(length if length is not None else len(data))}
        self.fail_after = fail_after
        self.reads = 0

    def read(self, size=-1):
        self.reads += 1
        if self.fail_after is not None and self.reads > self.fail_after:
            raise OSError("connection reset")
        return self.stream.read() if size == -1 else self.stream.read(size)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def gguf_str(text):
    data = text.encode("utf-8")
    return struct.pack("<Q", len(data)) + data


def gguf_kv_str(key, value):
    return gguf_str(key) + struct.pack("<I", 8) + gguf_str(value)


def gguf_kv_u32(key, value):
    return gguf_str(key) + struct.pack("<I", 4) + struct.pack("<I", value)


def gguf_sample():
    parts = [
        gguf_kv_str("general.architecture", "llama"),
        gguf_kv_str("general.name", "tiny"),
        gguf_kv_u32("llama.context_length", 8192),
        gguf_kv_u32("llama.block_count", 2),
        gguf_kv_u32("llama.embedding_length", 8),
        gguf_kv_u32("llama.attention.head_count", 2),
        gguf_str("llama.attention.head_count_kv") + struct.pack("<I", 9) + struct.pack("<IQ", 4, 2) + struct.pack("<II", 1, 1),
        gguf_str("llama.attention.key_length") + struct.pack("<I", 4) + struct.pack("<I", 4),
        gguf_str("tokenizer.ggml.tokens") + struct.pack("<I", 9) + struct.pack("<IQ", 8, 2) + gguf_str("a") + gguf_str("bb"),
        gguf_str("tokenizer.ggml.scores") + struct.pack("<I", 9) + struct.pack("<IQ", 6, 2) + struct.pack("<ff", 0.0, 0.0),
    ]
    return b"GGUF" + struct.pack("<I", 3) + struct.pack("<QQ", 0, len(parts)) + b"".join(parts)


SAMPLE_INFO = {"max_context": 8192, "layers": 2, "embedding": 8, "heads": 2, "kv_heads": 1, "head_dim": 4, "value_dim": 4}


class LocalCommandsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = tmp.name
        self.models = os.path.join(self.base, "models")
        patcher = mock.patch.dict(os.environ, {"APPDATA": self.base, "UCODE_MODEL_DIR": self.models})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_local(self, args, answers=()):
        printed = []
        answer_iter = iter(answers)

        def fake_input(prompt=""):
            if prompt:
                printed.append(prompt)
            try:
                return next(answer_iter)
            except StopIteration:
                raise EOFError

        with mock.patch("builtins.input", side_effect=fake_input), \
             mock.patch("builtins.print", side_effect=lambda *p, **k: printed.append(" ".join(str(x) for x in p))):
            local_commands.run(args)
        return plain("\n".join(printed))

    def test_hf_search_filters(self):
        captured = []
        payload = [
            {"id": "org/Good-GGUF", "downloads": 1200, "likes": 5, "tags": ["gguf", "text-generation"]},
            {"id": "org/Gated-GGUF", "downloads": 900, "tags": ["gguf"], "gated": "auto"},
            {"id": "org/NoTag", "downloads": 10, "tags": ["safetensors"]},
            {"id": "org/ByName-GGUF", "downloads": "7", "likes": None},
        ]

        def fake_get(url):
            captured.append(url)
            return payload

        with mock.patch.object(local_hf, "get_json", side_effect=fake_get):
            items = local_hf.hf_search("qwen 3")
        self.assertIn("filter=gguf", captured[0])
        self.assertIn("sort=downloads", captured[0])
        self.assertIn("limit=100", captured[0])
        self.assertIn("search=qwen+3", captured[0])
        self.assertEqual([item["id"] for item in items], ["org/Good-GGUF", "org/ByName-GGUF"])
        self.assertEqual(items[0]["downloads"], 1200)
        self.assertEqual(items[1]["downloads"], 7)

    def test_hf_files_and_group(self):
        captured = []
        payload = {"siblings": [
            {"rfilename": "model-Q8_0.gguf", "size": 3000},
            {"rfilename": "model-Q4_K_M.gguf", "lfs": {"size": 4000}},
            {"rfilename": "mmproj-vision.gguf", "size": 500},
            {"rfilename": "README.md", "size": 100},
            {"rfilename": "split-a-00001-of-00002.gguf", "size": 1000},
            {"rfilename": "split-a-00002-of-00002.gguf", "size": 1000},
            {"rfilename": "named.gguf-00001-of-00002.gguf", "size": 500},
            {"rfilename": "named.gguf-00002-of-00002.gguf", "size": 500},
            {"rfilename": "split-b-00002-of-00002.gguf", "size": 1000},
            {"rfilename": "bad.gguf"},
        ]}

        def fake_get(url):
            captured.append(url)
            return payload

        with mock.patch.object(local_hf, "get_json", side_effect=fake_get):
            raw = local_hf.hf_files("org/Model-GGUF")
        self.assertIn("?blobs=true", captured[0])
        names = [item["name"] for item in raw]
        self.assertNotIn("mmproj-vision.gguf", names)
        self.assertNotIn("README.md", names)
        self.assertIn("split-a-00001-of-00002.gguf", names)
        self.assertIn("split-a-00002-of-00002.gguf", names)
        self.assertEqual(raw[-1], {"name": "bad.gguf", "size": 0})
        grouped = local_hf.group_files(raw)
        self.assertEqual([entry["name"] for entry in grouped], [
            "model-Q4_K_M.gguf", "named.gguf", "split-a.gguf", "model-Q8_0.gguf", "bad.gguf",
        ])
        self.assertEqual(grouped[0]["size"], 4000)
        self.assertEqual(grouped[1]["size"], 1000)
        self.assertEqual(grouped[2]["size"], 2000)
        self.assertEqual([part["name"] for part in grouped[2]["parts"]], [
            "split-a-00001-of-00002.gguf", "split-a-00002-of-00002.gguf",
        ])
        self.assertTrue(all("split-b" not in part["name"] for entry in grouped for part in entry["parts"]))

    def test_browse_search_pick_and_download(self):
        with mock.patch.object(local_commands.local_hf, "hf_search", side_effect=[
            [{"id": "org/First-GGUF", "downloads": 10, "likes": 1}],
            [{"id": "org/Llama-GGUF", "downloads": 2000, "likes": 20}],
        ]) as search, \
             mock.patch.object(local_commands.local_hf, "hf_files", return_value=[
                 {"name": "llama-Q4_K_M.gguf", "size": 4000000000},
                 {"name": "llama-Q8_0.gguf", "size": 8000000000},
             ]), \
             mock.patch.object(local_commands, "setup", return_value={}) as setup:
            text = self.run_local("", answers=["s llama 3", "1", "1", "y"])
        self.assertIn("Hugging Face popular GGUF models", text)
        self.assertIn('Hugging Face GGUF models for "llama 3"', text)
        self.assertIn("recommended", text)
        self.assertEqual(search.call_args_list[0][0][0], "")
        self.assertEqual(search.call_args_list[1][0][0], "llama 3")
        setup.assert_called_once_with(
            "org/Llama-GGUF", "llama-Q4_K_M.gguf", 4000000000,
            [{"name": "llama-Q4_K_M.gguf", "size": 4000000000}],
        )

    def test_browse_split_file_parts(self):
        parts = [
            {"name": "big-Q4_K_M-00001-of-00002.gguf", "size": 3000000000},
            {"name": "big-Q4_K_M-00002-of-00002.gguf", "size": 2000000000},
        ]
        with mock.patch.object(local_commands.local_hf, "hf_search", return_value=[
            {"id": "org/Big-GGUF", "downloads": 5, "likes": 0},
        ]), \
             mock.patch.object(local_commands.local_hf, "hf_files", return_value=parts), \
             mock.patch.object(local_commands, "setup", return_value={}) as setup:
            text = self.run_local("", answers=["1", "1", "y"])
        self.assertIn("big-Q4_K_M.gguf", text)
        self.assertIn("2 parts", text)
        self.assertIn("recommended", text)
        setup.assert_called_once_with("org/Big-GGUF", "big-Q4_K_M.gguf", 5000000000, parts)

    def test_ram_warning_in_picker(self):
        with mock.patch.object(local_commands.local_hf, "hf_search", return_value=[
            {"id": "org/Huge-GGUF", "downloads": 5, "likes": 0},
        ]), \
             mock.patch.object(local_commands.local_hf, "hf_files", return_value=[
                 {"name": "huge-Q4_K_M.gguf", "size": 64 * GB},
             ]), \
             mock.patch.object(local_commands.local_system, "memory_info", return_value={"total": 8 * GB, "available": 8 * GB}), \
             mock.patch.object(local_commands, "setup") as setup:
            text = self.run_local("", answers=["1", "1", "n", "q"])
        self.assertIn("more than your system RAM (8.0 GB)", text)
        setup.assert_not_called()

    def test_browse_pages_and_no_results(self):
        items = [{"id": "org/M" + str(i) + "-GGUF", "downloads": i, "likes": 0} for i in range(10)]
        with mock.patch.object(local_commands.local_hf, "hf_search", return_value=items):
            text = self.run_local("", answers=["n", "p", "q"])
        self.assertIn("page 1/2 (10 models)", text)
        self.assertIn("page 2/2 (10 models)", text)
        self.assertIn("org/M8-GGUF", text)
        with mock.patch.object(local_commands.local_hf, "hf_search", return_value=[]):
            text = self.run_local("nothing")
        self.assertIn("No GGUF models found", text)
        with mock.patch.object(local_commands.local_hf, "hf_search", side_effect=local_hf.LocalError("network error: down")):
            text = self.run_local("qwen")
        self.assertIn("Could not search Hugging Face: network error: down", text)

    def test_choose_file_cancel_and_no_files(self):
        with mock.patch.object(local_commands.local_hf, "hf_files", return_value=[{"name": "m-Q4_K_M.gguf", "size": 10}]), \
             mock.patch.object(local_commands, "setup") as setup:
            text = self.run_local("", answers=["1", "n", "q"])
        self.assertIn("(10 B)", text)
        setup.assert_not_called()
        with mock.patch.object(local_commands.local_hf, "hf_files", return_value=[]):
            self.assertIn("has no GGUF files", self.run_local("", answers=["1"]))

    def test_download_progress_and_replace(self):
        target = os.path.join(self.base, "Model", "file.gguf")
        seen = []
        with mock.patch.object(local_hf.urllib.request, "urlopen", return_value=FakeResponse(b"abcdef")):
            local_hf.download("https://example.com/file.gguf", target, lambda done, total: seen.append((done, total)))
        with open(target, "rb") as file:
            self.assertEqual(file.read(), b"abcdef")
        self.assertFalse(os.path.exists(target + ".part"))
        self.assertEqual(seen[-1], (6, 6))

    def test_download_errors(self):
        target = os.path.join(self.base, "x.gguf")
        err = urllib.error.HTTPError("https://x", 404, "Not Found", {}, io.BytesIO(b""))
        with mock.patch.object(local_hf.urllib.request, "urlopen", side_effect=err):
            with self.assertRaises(local_hf.LocalError) as ctx:
                local_hf.download("https://x/file.gguf", target)
        self.assertIn("HTTP 404", str(ctx.exception))
        resp = FakeResponse(b"abc", fail_after=1)
        with mock.patch.object(local_hf.urllib.request, "urlopen", return_value=resp):
            with self.assertRaises(local_hf.LocalError):
                local_hf.download("https://x/file.gguf", target)
        self.assertFalse(os.path.exists(target + ".part"))
        self.assertFalse(os.path.exists(target))
        short = FakeResponse(b"abc", length=10)
        with mock.patch.object(local_hf.urllib.request, "urlopen", return_value=short):
            with self.assertRaises(local_hf.LocalError) as ctx:
                local_hf.download("https://x/file.gguf", target)
        self.assertIn("stopped early", str(ctx.exception))
        self.assertFalse(os.path.exists(target + ".part"))
        self.assertFalse(os.path.exists(target))

    def test_gguf_info_parse(self):
        path = os.path.join(self.base, "tiny.gguf")
        with open(path, "wb") as file:
            file.write(gguf_sample())
        self.assertEqual(local_hf.gguf_info(path), SAMPLE_INFO)
        bad = os.path.join(self.base, "bad.gguf")
        with open(bad, "wb") as file:
            file.write(b"not a gguf")
        self.assertEqual(local_hf.gguf_info(bad), {})
        self.assertEqual(local_hf.gguf_info(os.path.join(self.base, "missing.gguf")), {})

    def test_auto_context(self):
        info = {"max_context": 131072, "layers": 32, "kv_heads": 8, "head_dim": 128, "value_dim": 128}
        self.assertEqual(local_system.auto_context(info, 0, {"total": 64 * GB, "available": 64 * GB}), 32768)
        self.assertEqual(local_system.auto_context(info, 0, {"total": 2 * GB, "available": 2 * GB}), 10240)
        self.assertEqual(local_system.auto_context(info, 0, {"total": 1 * GB, "available": 1 * GB}), 2048)
        self.assertEqual(local_system.auto_context(info, 1 * GB, {"total": 2 * GB, "available": 2 * GB}), 2048)
        small = dict(info, max_context=4096)
        self.assertEqual(local_system.auto_context(small, 0, {"total": 8 * GB, "available": 8 * GB}), 4096)
        self.assertEqual(local_system.auto_context(info, 0, {}), 8192)
        self.assertEqual(local_system.auto_context({}, 0, {"total": 8 * GB, "available": 8 * GB}), 4096)

    def test_runtime_asset_selection(self):
        releases = [{"assets": [
            {"name": "cudart-llama-bin-win-cuda-12.4-x64.zip", "browser_download_url": "https://x/cuda.zip", "size": 1},
            {"name": "llama-b1-bin-win-cuda-12.4-x64.zip", "browser_download_url": "https://x/cudallama.zip", "size": 2},
            {"name": "llama-b1-bin-win-vulkan-x64.zip", "browser_download_url": "https://x/vk.zip", "size": 3},
            {"name": "llama-b1-bin-win-cpu-x64.zip", "browser_download_url": "https://x/cpu.zip", "size": 4},
            {"name": "llama-b1-bin-win-cpu-arm64.zip", "browser_download_url": "https://x/cpuarm.zip", "size": 4},
            {"name": "llama-b1-bin-ubuntu-x64.tar.gz", "browser_download_url": "https://x/linux.tar.gz", "size": 5},
            {"name": "llama-b1-bin-ubuntu-vulkan-x64.tar.gz", "browser_download_url": "https://x/linuxvk.tar.gz", "size": 6},
            {"name": "llama-b1-bin-ubuntu-arm64.tar.gz", "browser_download_url": "https://x/linuxarm.tar.gz", "size": 7},
            {"name": "llama-b1-bin-macos-arm64.tar.gz", "browser_download_url": "https://x/macarm.tar.gz", "size": 8},
        ]}]
        with mock.patch.object(local_runtime, "get_json", return_value=releases):
            with mock.patch.object(local_runtime.os, "name", "nt"), \
                 mock.patch.object(local_runtime.platform, "machine", return_value="AMD64"), \
                 mock.patch.object(local_runtime, "vulkan_available", return_value=True):
                asset = local_runtime.runtime_asset()
                self.assertEqual((asset["name"], asset["variant"]), ("llama-b1-bin-win-vulkan-x64.zip", "vulkan"))
                self.assertEqual(asset["dir"], "llama-b1-bin-win-vulkan-x64")
                self.assertEqual(local_runtime.runtime_asset("cpu")["name"], "llama-b1-bin-win-cpu-x64.zip")
            with mock.patch.object(local_runtime.os, "name", "nt"), \
                 mock.patch.object(local_runtime.platform, "machine", return_value="AMD64"), \
                 mock.patch.object(local_runtime, "vulkan_available", return_value=False):
                self.assertEqual(local_runtime.runtime_asset()["name"], "llama-b1-bin-win-cpu-x64.zip")
            with mock.patch.object(local_runtime.os, "name", "nt"), \
                 mock.patch.object(local_runtime.platform, "machine", return_value="ARM64"), \
                 mock.patch.object(local_runtime, "vulkan_available", return_value=True):
                asset = local_runtime.runtime_asset()
                self.assertEqual((asset["name"], asset["variant"]), ("llama-b1-bin-win-cpu-arm64.zip", "cpu"))
            with mock.patch.object(local_runtime.os, "name", "posix"), \
                 mock.patch.object(local_runtime.sys, "platform", "linux"), \
                 mock.patch.object(local_runtime.platform, "machine", return_value="x86_64"), \
                 mock.patch.object(local_runtime, "vulkan_available", return_value=True):
                self.assertEqual(local_runtime.runtime_asset()["name"], "llama-b1-bin-ubuntu-vulkan-x64.tar.gz")
                self.assertEqual(local_runtime.runtime_asset("cpu")["name"], "llama-b1-bin-ubuntu-x64.tar.gz")
            with mock.patch.object(local_runtime.os, "name", "posix"), \
                 mock.patch.object(local_runtime.sys, "platform", "linux"), \
                 mock.patch.object(local_runtime.platform, "machine", return_value="x86_64"), \
                 mock.patch.object(local_runtime, "vulkan_available", return_value=False):
                self.assertEqual(local_runtime.runtime_asset()["name"], "llama-b1-bin-ubuntu-x64.tar.gz")
                asset = local_runtime.runtime_asset("vulkan")
                self.assertEqual((asset["name"], asset["variant"]), ("llama-b1-bin-ubuntu-vulkan-x64.tar.gz", "vulkan"))
            with mock.patch.object(local_runtime.os, "name", "posix"), \
                 mock.patch.object(local_runtime.sys, "platform", "linux"), \
                 mock.patch.object(local_runtime.platform, "machine", return_value="aarch64"), \
                 mock.patch.object(local_runtime, "vulkan_available", return_value=False):
                self.assertEqual(local_runtime.runtime_asset()["name"], "llama-b1-bin-ubuntu-arm64.tar.gz")
            with mock.patch.object(local_runtime.os, "name", "posix"), \
                 mock.patch.object(local_runtime.sys, "platform", "darwin"), \
                 mock.patch.object(local_runtime.platform, "machine", return_value="arm64"):
                asset = local_runtime.runtime_asset()
                self.assertEqual((asset["name"], asset["variant"]), ("llama-b1-bin-macos-arm64.tar.gz", "metal"))

    def test_runtime_asset_missing_explicit_variant(self):
        releases = [{"assets": [{"name": "llama-b1-bin-ubuntu-x64.tar.gz", "browser_download_url": "https://x/cpu", "size": 1}]}]
        with mock.patch.object(local_runtime, "get_json", return_value=releases), \
             mock.patch.object(local_runtime.os, "name", "posix"), \
             mock.patch.object(local_runtime.sys, "platform", "linux"), \
             mock.patch.object(local_runtime.platform, "machine", return_value="x86_64"):
            with self.assertRaises(local_runtime.LocalError):
                local_runtime.runtime_asset("vulkan")

    def test_port_of(self):
        self.assertEqual(local_runtime.port_of({"port": 9001}), 9001)
        self.assertEqual(local_runtime.port_of({"port": "abc"}), local_runtime.DEFAULT_PORT)
        self.assertEqual(local_runtime.port_of({"port": 70000}), local_runtime.DEFAULT_PORT)
        self.assertEqual(local_runtime.port_of({}), local_runtime.DEFAULT_PORT)

    def test_install_runtime_rejects_bad_zip_path(self):
        archive_path = os.path.join(self.base, "llama-bad.zip")
        with zipfile.ZipFile(archive_path, "w") as bundle:
            bundle.writestr("../evil.txt", b"bad")
            bundle.writestr("llama-server.exe", b"exe")
        asset = {"name": "llama-bad.zip", "url": "https://x/llama-bad.zip", "size": 20, "label": "CPU", "variant": "cpu", "dir": "llama-bad"}

        def fake_download(url, target, progress=None):
            shutil.copy(archive_path, target)

        with mock.patch.object(local_runtime, "download", side_effect=fake_download):
            with self.assertRaises(local_runtime.LocalError) as ctx:
                local_runtime.install_runtime(asset)
        self.assertIn("Bad path in archive", str(ctx.exception))
        self.assertFalse(os.path.exists(os.path.join(local_runtime.runtime_dir(), "evil.txt")))

    def test_runtime_asset_intel_mac_pages_and_missing(self):
        pages = [
            [{"assets": [{"name": "llama-b2-bin-macos-arm64.tar.gz", "browser_download_url": "https://x/a", "size": 1}]}],
            [{"assets": [{"name": "llama-b1-bin-macos-x64.tar.gz", "browser_download_url": "https://x/intel", "size": 2}]}],
        ]
        calls = []

        def fake_get(url):
            calls.append(url)
            return pages[min(len(calls) - 1, len(pages) - 1)]

        with mock.patch.object(local_runtime, "get_json", side_effect=fake_get), \
             mock.patch.object(local_runtime.os, "name", "posix"), \
             mock.patch.object(local_runtime.sys, "platform", "darwin"), \
             mock.patch.object(local_runtime.platform, "machine", return_value="x86_64"):
            asset = local_runtime.runtime_asset()
        self.assertEqual(asset["name"], "llama-b1-bin-macos-x64.tar.gz")
        self.assertEqual(asset["label"], "macOS Intel (Metal)")
        self.assertEqual(len(calls), 2)
        self.assertIn("&page=2", calls[1])
        with mock.patch.object(local_runtime, "get_json", return_value=[{"assets": []}]), \
             mock.patch.object(local_runtime.os, "name", "posix"), \
             mock.patch.object(local_runtime.sys, "platform", "linux"), \
             mock.patch.object(local_runtime.platform, "machine", return_value="x86_64"), \
             mock.patch.object(local_runtime, "vulkan_available", return_value=False):
            with self.assertRaises(local_runtime.LocalError):
                local_runtime.runtime_asset()

    def test_install_runtime_extracts_zip(self):
        archive_path = os.path.join(self.base, "llama-test.zip")
        with zipfile.ZipFile(archive_path, "w") as bundle:
            bundle.writestr("build/bin/llama-server.exe", b"exe")
            bundle.writestr("build/bin/llama.dll", b"dll")
        asset = {"name": "llama-test.zip", "url": "https://x/llama-test.zip", "size": 20, "label": "CPU", "variant": "cpu", "dir": "llama-test"}

        def fake_download(url, target, progress=None):
            shutil.copy(archive_path, target)

        with mock.patch.object(local_runtime, "download", side_effect=fake_download):
            binary = local_runtime.install_runtime(asset)
        self.assertEqual(binary, os.path.join(local_runtime.runtime_dir(), "llama-test", "build", "bin", "llama-server.exe"))
        self.assertTrue(os.path.isfile(binary))
        self.assertTrue(os.path.isfile(os.path.join(os.path.dirname(binary), "llama.dll")))
        self.assertFalse(os.path.exists(os.path.join(local_runtime.runtime_dir(), "llama-test.zip")))

    def test_launch_kills_proc_on_failure(self):
        proc = mock.MagicMock(pid=5)
        proc.poll.return_value = None
        with mock.patch.object(local_runtime, "start_server", return_value=proc), \
             mock.patch.object(local_runtime, "wait_ready", side_effect=local_runtime.LocalError("the model did not load")), \
             mock.patch("builtins.print"):
            with self.assertRaises(local_runtime.LocalError):
                local_runtime.launch("/bin/llama-server", "m.gguf", 9001, "m", 4096)
        proc.terminate.assert_called_once()
        ready = mock.MagicMock(pid=6)
        with mock.patch.object(local_runtime, "start_server", return_value=ready), \
             mock.patch.object(local_runtime, "wait_ready", return_value=True), \
             mock.patch("builtins.print"):
            self.assertIs(local_runtime.launch("/bin/llama-server", "m.gguf", 9001, "m", 4096), ready)

    def _setup_mocks(self, info=SAMPLE_INFO, memory=None, launch_proc=None):
        memory = memory or {"total": 8 * GB, "available": 8 * GB}
        proc = launch_proc or mock.MagicMock(pid=4242)

        def fake_download(url, target, progress=None):
            os.makedirs(os.path.dirname(target), exist_ok=True)
            name = os.path.basename(target)
            if "split" in name and "00001" in name:
                data = b"abc"
            elif "split" in name:
                data = b"de"
            else:
                data = b"1234"
            with open(target, "wb") as file:
                file.write(data)

        return memory, proc, fake_download

    def test_setup_downloads_and_configures(self):
        config.save({"providers": {"deepseek": {"name": "DeepSeek", "api_key": "k", "model": "m"}}, "active_provider": "deepseek"})
        memory, proc, fake_download = self._setup_mocks()
        printed = []
        with mock.patch.object(local_commands.local_hf, "download", side_effect=fake_download) as download, \
             mock.patch.object(local_commands.local_hf, "gguf_info", return_value=SAMPLE_INFO), \
             mock.patch.object(local_commands.local_system, "memory_info", return_value=memory), \
             mock.patch.object(local_commands.local_runtime, "find_binary", return_value="/rt/llama-server"), \
             mock.patch.object(local_commands.local_runtime, "launch", return_value=proc) as launch, \
             mock.patch.object(local_commands.local_runtime, "free_port", return_value=9001), \
             mock.patch("builtins.print", side_effect=lambda *p, **k: printed.append(" ".join(str(x) for x in p))):
            settings = local_commands.setup("Org/Model-GGUF", "Model-Q4_K_M.gguf", 4)
        target = os.path.join(self.models, "Org", "Model-GGUF", "Model-Q4_K_M.gguf")
        self.assertTrue(download.call_args[0][0].endswith("/Org/Model-GGUF/resolve/main/Model-Q4_K_M.gguf"))
        self.assertEqual(download.call_args[0][1], target)
        self.assertEqual(settings["context"], 8192)
        launch.assert_called_once_with("/rt/llama-server", target, 9001, "Model-Q4_K_M", 8192)
        data = config.load()
        self.assertEqual(data["active_provider"], "local")
        self.assertEqual(data["fallback_provider"], "deepseek")
        self.assertEqual(data["providers"]["local"]["base_url"], "http://127.0.0.1:9001/v1")
        self.assertEqual(data["providers"]["local"]["model"], "Model-Q4_K_M")
        self.assertEqual(data["providers"]["local"]["api_key"], "")
        self.assertEqual(settings["pid"], 4242)
        self.assertEqual(settings["file"], "Model-Q4_K_M.gguf")
        self.assertEqual(settings["parts"], ["Model-Q4_K_M.gguf"])
        self.assertEqual(data["local"]["model_path"], target)
        self.assertEqual(data["local"]["context"], 8192)
        self.assertIn("context: 8192", plain("\n".join(printed)))

    def test_setup_split_parts(self):
        config.save({"providers": {"deepseek": {"name": "DeepSeek", "api_key": "k", "model": "m"}}, "active_provider": "deepseek"})
        memory, proc, fake_download = self._setup_mocks()
        parts = [
            {"name": "split-Q4_K_M-00001-of-00002.gguf", "size": 3},
            {"name": "split-Q4_K_M-00002-of-00002.gguf", "size": 2},
        ]
        with mock.patch.object(local_commands.local_hf, "download", side_effect=fake_download) as download, \
             mock.patch.object(local_commands.local_hf, "gguf_info", return_value=SAMPLE_INFO), \
             mock.patch.object(local_commands.local_system, "memory_info", return_value=memory), \
             mock.patch.object(local_commands.local_runtime, "find_binary", return_value="/rt/llama-server"), \
             mock.patch.object(local_commands.local_runtime, "launch", return_value=proc) as launch, \
             mock.patch.object(local_commands.local_runtime, "free_port", return_value=9002), \
             mock.patch("builtins.print"):
            settings = local_commands.setup("Org/Model-GGUF", "split-Q4_K_M.gguf", 5, parts)
        self.assertEqual(download.call_count, 2)
        self.assertTrue(download.call_args_list[0][0][0].endswith("resolve/main/split-Q4_K_M-00001-of-00002.gguf"))
        self.assertTrue(download.call_args_list[1][0][0].endswith("resolve/main/split-Q4_K_M-00002-of-00002.gguf"))
        first = os.path.join(self.models, "Org", "Model-GGUF", "split-Q4_K_M-00001-of-00002.gguf")
        launch.assert_called_once_with("/rt/llama-server", first, 9002, "split-Q4_K_M", 8192)
        self.assertEqual(settings["model_path"], first)
        self.assertEqual(settings["file"], "split-Q4_K_M.gguf")
        self.assertEqual(settings["parts"], ["split-Q4_K_M-00001-of-00002.gguf", "split-Q4_K_M-00002-of-00002.gguf"])

    def test_setup_size_mismatch(self):
        def bad_download(url, target, progress=None):
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as file:
                file.write(b"x")

        with mock.patch.object(local_commands.local_hf, "download", side_effect=bad_download), \
             mock.patch.object(local_commands.local_runtime, "find_binary", return_value="/rt/llama-server") as find, \
             mock.patch.object(local_commands.local_runtime, "launch") as launch, \
             mock.patch("builtins.print"):
            with self.assertRaises(local_commands.LocalError) as ctx:
                local_commands.setup("Org/M", "m.gguf", 10)
        self.assertIn("size does not match", str(ctx.exception))
        launch.assert_not_called()
        find.assert_not_called()
        target = os.path.join(self.models, "Org", "M", "m.gguf")
        self.assertFalse(os.path.exists(target))
        self.assertNotIn("local", config.load())

    def test_setup_installs_runtime_and_falls_back_to_cpu(self):
        memory, proc, fake_download = self._setup_mocks()
        vulkan_asset = {"name": "llama-b1-bin-win-vulkan-x64.zip", "size": 30 * MB, "label": "Windows x64 (Vulkan)", "variant": "vulkan", "dir": "llama-b1-bin-win-vulkan-x64", "url": "https://x/vk.zip"}
        cpu_asset = dict(vulkan_asset, name="llama-b1-bin-win-cpu-x64.zip", label="Windows x64 (CPU)", variant="cpu", dir="llama-b1-bin-win-cpu-x64", url="https://x/cpu.zip")
        with mock.patch.object(local_commands.local_hf, "download", side_effect=fake_download), \
             mock.patch.object(local_commands.local_hf, "gguf_info", return_value=SAMPLE_INFO), \
             mock.patch.object(local_commands.local_system, "memory_info", return_value=memory), \
             mock.patch.object(local_commands.local_runtime, "find_binary", return_value=None), \
             mock.patch.object(local_commands.local_runtime, "runtime_asset", side_effect=[vulkan_asset, cpu_asset]) as asset, \
             mock.patch.object(local_commands.local_runtime, "install_runtime", side_effect=[
                 "/rt/llama-b1-bin-win-vulkan-x64/llama-server.exe",
                 "/rt/llama-b1-bin-win-cpu-x64/llama-server.exe",
             ]) as install, \
             mock.patch.object(local_commands.local_runtime, "launch", side_effect=[local_commands.LocalError("llama-server exited early."), proc]) as launch, \
             mock.patch.object(local_commands.local_runtime, "free_port", return_value=9003), \
             mock.patch("builtins.print"):
            settings = local_commands.setup("Org/M", "m.gguf", 4)
        self.assertEqual(asset.call_args_list, [mock.call(), mock.call("cpu")])
        self.assertEqual(install.call_count, 2)
        self.assertEqual(launch.call_count, 2)
        self.assertEqual(settings["binary"], "/rt/llama-b1-bin-win-cpu-x64/llama-server.exe")
        self.assertEqual(config.load()["local"]["binary"], settings["binary"])

    def test_setup_keeps_subfolders(self):
        memory, proc, _ = self._setup_mocks(memory={"total": 8 * GB, "available": 8 * GB})

        def fake_download(url, target, progress=None):
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as file:
                file.write(b"x")

        parts = [{"name": "A/m.gguf", "size": 1}, {"name": "B/m.gguf", "size": 1}]
        with mock.patch.object(local_commands.local_hf, "download", side_effect=fake_download) as download, \
             mock.patch.object(local_commands.local_hf, "gguf_info", return_value={}), \
             mock.patch.object(local_commands.local_system, "memory_info", return_value=memory), \
             mock.patch.object(local_commands.local_runtime, "find_binary", return_value="/rt/llama-server"), \
             mock.patch.object(local_commands.local_runtime, "launch", return_value=proc) as launch, \
             mock.patch.object(local_commands.local_runtime, "free_port", return_value=9005), \
             mock.patch("builtins.print"):
            settings = local_commands.setup("Org/M", "m.gguf", 2, parts)
        folder = os.path.join(self.models, "Org", "M")
        first = os.path.join(folder, "A", "m.gguf")
        second = os.path.join(folder, "B", "m.gguf")
        self.assertTrue(os.path.isfile(first))
        self.assertTrue(os.path.isfile(second))
        self.assertEqual(download.call_count, 2)
        launch.assert_called_once_with("/rt/llama-server", first, 9005, "m", 4096)
        self.assertEqual(settings["parts"], ["A/m.gguf", "B/m.gguf"])
        with mock.patch.object(local_commands.local_hf, "gguf_info", return_value={}), \
             mock.patch.object(local_commands.local_system, "memory_info", return_value={"total": 8 * GB, "available": 1 * GB}):
            context = local_commands._context_for(settings)
        self.assertEqual(context, local_system.auto_context({}, 2, {"total": 8 * GB, "available": 1 * GB}))

    def test_context_for_recomputes_legacy_context(self):
        folder = os.path.join(self.models, "Org", "M")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "m.gguf")
        with open(path, "wb") as file:
            file.write(gguf_sample())
        with mock.patch.object(local_commands.local_system, "memory_info", return_value={"total": 8 * GB, "available": 8 * GB}):
            legacy = local_commands._context_for({"model_path": path, "context": 16384})
            current = local_commands._context_for({"repo": "Org/M", "model_path": path, "parts": ["m.gguf"], "context": 16384})
        self.assertEqual(legacy, 8192)
        self.assertEqual(current, 8192)

    def test_setup_skips_existing_and_disk_space(self):
        folder = os.path.join(self.models, "Org", "M")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "m.gguf")
        with open(path, "wb") as file:
            file.write(b"1234")
        memory, proc, _ = self._setup_mocks()
        with mock.patch.object(local_commands.local_hf, "download") as download, \
             mock.patch.object(local_commands.local_hf, "gguf_info", return_value=SAMPLE_INFO), \
             mock.patch.object(local_commands.local_system, "memory_info", return_value=memory), \
             mock.patch.object(local_commands.local_runtime, "find_binary", return_value="/rt/llama-server"), \
             mock.patch.object(local_commands.local_runtime, "launch", return_value=proc), \
             mock.patch.object(local_commands.local_runtime, "free_port", return_value=9006), \
             mock.patch("builtins.print") as printed:
            local_commands.setup("Org/M", "m.gguf", 4)
        download.assert_not_called()
        self.assertIn("Already downloaded", "\n".join(str(call.args[0]) for call in printed.call_args_list if call.args))
        with mock.patch.object(local_commands.shutil, "disk_usage") as usage, \
             mock.patch.object(local_commands.local_hf, "download") as download, \
             mock.patch.object(local_commands.local_system, "memory_info", return_value=memory), \
             mock.patch("builtins.print"):
            usage.return_value.free = 100
            with self.assertRaises(local_commands.LocalError) as ctx:
                local_commands.setup("Org/Other", "big.gguf", 10 * GB)
        self.assertIn("not enough disk space", str(ctx.exception))
        download.assert_not_called()

    def test_setup_launch_failure_no_fallback(self):
        _, _, fake_download = self._setup_mocks()
        with mock.patch.object(local_commands.local_hf, "download", side_effect=fake_download), \
             mock.patch.object(local_commands.local_hf, "gguf_info", return_value=SAMPLE_INFO), \
             mock.patch.object(local_commands.local_system, "memory_info", return_value={"total": 8 * GB, "available": 8 * GB}), \
             mock.patch.object(local_commands.local_runtime, "find_binary", return_value="/rt/llama-server"), \
             mock.patch.object(local_commands.local_runtime, "launch", side_effect=local_commands.LocalError("the model did not load")), \
             mock.patch.object(local_commands.local_runtime, "free_port", return_value=9003), \
             mock.patch("builtins.print"):
            with self.assertRaises(local_commands.LocalError):
                local_commands.setup("Org/M", "m.gguf", 4)
        self.assertNotIn("local", config.load())

    def test_ensure_running(self):
        with mock.patch.object(config, "load", return_value={"active_provider": "deepseek"}), \
             mock.patch.object(local_runtime, "launch") as launch:
            self.assertFalse(local_commands.ensure_running())
        launch.assert_not_called()
        model = os.path.join(self.base, "m.gguf")
        with open(model, "wb") as file:
            file.write(b"x")
        binary = os.path.join(self.base, "llama-server")
        with open(binary, "wb") as file:
            file.write(b"x")
        data = {
            "active_provider": "local",
            "providers": {"local": {"name": "Local (llama.cpp)", "api_key": "", "model": "m", "base_url": "http://127.0.0.1:9001/v1"}},
            "local": {"model_path": model, "port": 9001, "binary": binary, "alias": "m", "context": 16384},
        }
        config.save(data)
        with mock.patch.object(local_runtime, "healthy", return_value=True), \
             mock.patch.object(local_runtime, "launch") as launch:
            self.assertTrue(local_commands.ensure_running())
        launch.assert_not_called()
        proc = mock.MagicMock(pid=99)
        with mock.patch.object(local_runtime, "healthy", return_value=False), \
             mock.patch.object(local_runtime, "launch", return_value=proc) as launch, \
             mock.patch("builtins.print"):
            self.assertTrue(local_commands.ensure_running())
        launch.assert_called_once_with(binary, model, 9001, "m", 16384)
        self.assertEqual(config.load()["local"]["pid"], 99)
        with mock.patch.object(local_runtime, "healthy", return_value=False), \
             mock.patch.object(local_runtime, "launch", side_effect=local_runtime.LocalError("timeout")), \
             mock.patch("builtins.print"):
            self.assertFalse(local_commands.ensure_running())

    def test_status_start_stop(self):
        text = self.run_local("status")
        self.assertIn("No local model is set up", text)
        model = os.path.join(self.base, "m.gguf")
        with open(model, "wb") as file:
            file.write(b"x")
        data = {
            "active_provider": "local",
            "providers": {"local": {"name": "Local (llama.cpp)", "api_key": "", "model": "m", "base_url": "http://127.0.0.1:9001/v1"}},
            "local": {"model_path": model, "port": 9001, "pid": 55, "alias": "m", "repo": "Org/M", "context": 4096},
        }
        config.save(data)
        with mock.patch.object(local_runtime, "healthy", return_value=True):
            text = self.run_local("status")
        self.assertIn("running", text)
        self.assertIn("context: 4096", text)
        self.assertIn("active:  yes", text)
        with mock.patch.object(local_runtime, "pid_is_server", return_value=True), \
             mock.patch.object(local_runtime, "stop_pid", return_value=False) as stop:
            text = self.run_local("stop")
        stop.assert_called_once_with(55)
        self.assertIn("Could not stop the local model server", text)
        self.assertEqual(config.load()["local"]["pid"], 55)
        with mock.patch.object(local_runtime, "pid_is_server", return_value=True), \
             mock.patch.object(local_runtime, "stop_pid", return_value=True) as stop:
            text = self.run_local("stop")
        stop.assert_called_once_with(55)
        self.assertIn("Stopped the local model server.", text)
        self.assertIsNone(config.load()["local"]["pid"])
        with mock.patch.object(local_runtime, "stop_pid") as stop:
            text = self.run_local("stop")
        self.assertIn("No local model server is running.", text)
        stop.assert_not_called()
        proc = mock.MagicMock(pid=77)
        with mock.patch.object(local_runtime, "healthy", return_value=False), \
             mock.patch.object(local_runtime, "find_binary", return_value="/bin/llama-server"), \
             mock.patch.object(local_runtime, "launch", return_value=proc) as launch:
            text = self.run_local("start")
        self.assertIn("Local model server started", text)
        launch.assert_called_once_with("/bin/llama-server", model, 9001, "m", 4096)
        self.assertEqual(config.load()["local"]["pid"], 77)
        with mock.patch.object(local_runtime, "healthy", return_value=True):
            self.assertIn("already running", self.run_local("start"))

    def test_local_error_advice(self):
        text = errors.explain(providers.get("local"), providers.ProviderError("down", None, "network"))
        self.assertIn("/local start", text)
        self.assertIn("/local to set up", text)


if __name__ == "__main__":
    unittest.main()
