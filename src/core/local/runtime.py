# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import os
import platform
import re
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import time
import urllib.request
import zipfile

from ...ui import theme
from ..app import config
from .hf import LocalError, download, get_json
from .system import vulkan_available

DEFAULT_PORT = 8080
START_TIMEOUT = 180
RELEASES_URL = "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=30"
MAX_RELEASE_PAGES = 5


def runtime_dir():
    return os.path.join(os.path.dirname(config.path()), "runtime")


def log_path():
    return os.path.join(os.path.dirname(config.path()), "llama-server.log")


def _archive_stem(name):
    return re.sub(r"\.(zip|tar\.gz|tgz)$", "", name, flags=re.IGNORECASE)


def _find_runtime_binary(folder):
    found = []
    if not os.path.isdir(folder):
        return None
    for current, _dirs, files in os.walk(folder):
        for name in files:
            if name.lower() in ("llama-server.exe", "llama-server"):
                found.append(os.path.join(current, name))
    if not found:
        return None
    found.sort(key=len)
    return found[0]


def find_binary(data=None):
    settings = data.get("local") if isinstance(data, dict) else None
    if isinstance(settings, dict) and settings.get("binary") and os.path.isfile(str(settings["binary"])):
        return str(settings["binary"])
    for name in ("llama-server", "llama-server.exe"):
        path = shutil.which(name)
        if path:
            return path
    return _find_runtime_binary(runtime_dir())


def _platform_choices(variant="auto"):
    machine = platform.machine().lower()
    arm = machine in ("arm64", "aarch64")
    if os.name == "nt":
        if arm:
            cpu = ("cpu", "Windows arm64 (CPU)", ("win-cpu-arm64.zip",))
            vk = ("vulkan", "Windows arm64 (Vulkan)", ("win-vulkan-arm64.zip",))
        else:
            cpu = ("cpu", "Windows x64 (CPU)", ("win-cpu-x64.zip",))
            vk = ("vulkan", "Windows x64 (Vulkan)", ("win-vulkan-x64.zip",))
        if variant == "cpu":
            return [cpu]
        if variant == "vulkan":
            return [vk]
        return [vk, cpu] if vulkan_available() else [cpu]
    if sys.platform == "darwin":
        if arm:
            return [("metal", "macOS arm64 (Metal)", ("macos-arm64.tar.gz",))]
        return [("metal", "macOS Intel (Metal)", ("macos-x64.tar.gz",))]
    if sys.platform.startswith("linux"):
        if arm:
            cpu = ("cpu", "Linux arm64 (CPU)", ("ubuntu-arm64.tar.gz",))
            vk = ("vulkan", "Linux arm64 (Vulkan)", ("ubuntu-vulkan-arm64.tar.gz",))
        else:
            cpu = ("cpu", "Linux x64 (CPU)", ("ubuntu-x64.tar.gz",))
            vk = ("vulkan", "Linux x64 (Vulkan)", ("ubuntu-vulkan-x64.tar.gz",))
        if variant == "cpu":
            return [cpu]
        if variant == "vulkan":
            return [vk]
        return [vk, cpu] if vulkan_available() else [cpu]
    raise LocalError("U-Code has no prebuilt llama.cpp for this system. Install llama.cpp and add llama-server to PATH.")


def runtime_asset(variant="auto"):
    choices = _platform_choices(variant)
    for page in range(1, MAX_RELEASE_PAGES + 1):
        url = RELEASES_URL + ("&page=" + str(page) if page > 1 else "")
        data = get_json(url)
        releases = data if isinstance(data, list) else []
        if not releases:
            break
        for release in releases:
            assets = release.get("assets") or []
            for variant_name, label, suffixes in choices:
                for asset in assets:
                    name = str(asset.get("name") or "")
                    lower = name.lower()
                    if not lower.startswith("llama-"):
                        continue
                    if any(lower.endswith(suffix) for suffix in suffixes):
                        return {
                            "name": name,
                            "url": asset.get("browser_download_url"),
                            "size": int(asset.get("size") or 0),
                            "label": label,
                            "variant": variant_name,
                            "dir": _archive_stem(name),
                        }
    raise LocalError("Could not find a prebuilt llama.cpp download for this system. Install llama.cpp and add llama-server to PATH.")


def _inside(root, path):
    try:
        return os.path.commonpath([root, path]) == root
    except ValueError:
        return False


def _extract_zip(archive, target):
    with zipfile.ZipFile(archive) as bundle:
        root = os.path.abspath(target)
        for name in bundle.namelist():
            full = os.path.abspath(os.path.join(target, name))
            if not _inside(root, full):
                raise LocalError("Bad path in archive: " + name)
        bundle.extractall(target)


def _extract_tar(archive, target):
    with tarfile.open(archive, "r:*") as bundle:
        root = os.path.abspath(target)
        for member in bundle.getmembers():
            full = os.path.abspath(os.path.join(target, member.name))
            if not _inside(root, full) or member.isdev():
                raise LocalError("Bad path in archive: " + member.name)
            if member.issym() or member.islnk():
                link = os.path.abspath(os.path.join(os.path.dirname(full), member.linkname))
                if not _inside(root, link):
                    raise LocalError("Bad path in archive: " + member.name)
        if hasattr(tarfile, "data_filter"):
            bundle.extractall(target, filter="data")
        else:
            bundle.extractall(target)


def install_runtime(asset=None, on_progress=None):
    asset = asset or runtime_asset()
    folder = runtime_dir()
    os.makedirs(folder, exist_ok=True)
    archive = os.path.join(folder, os.path.basename(asset["name"]))
    target = os.path.join(folder, asset["dir"])
    try:
        download(asset["url"], archive, on_progress)
        os.makedirs(target, exist_ok=True)
        if archive.lower().endswith(".zip"):
            _extract_zip(archive, target)
        else:
            _extract_tar(archive, target)
    except LocalError:
        _remove(archive)
        raise
    except (OSError, zipfile.BadZipFile, tarfile.TarError, ValueError) as err:
        _remove(archive)
        raise LocalError("could not extract llama.cpp: " + str(err))
    _remove(archive)
    binary = _find_runtime_binary(target)
    if not binary:
        raise LocalError("The llama.cpp download did not contain llama-server.")
    if os.name != "nt":
        try:
            os.chmod(binary, 0o755)
        except OSError:
            pass
    return binary


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def healthy(port, timeout=2):
    if not port:
        return False
    url = "http://127.0.0.1:" + str(port) + "/v1/models"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as res:
            return res.status == 200
    except Exception:
        return False


def free_port(preferred=0):
    candidates = []
    try:
        if preferred:
            candidates.append(int(preferred))
    except (TypeError, ValueError):
        pass
    for port in candidates + [DEFAULT_PORT]:
        if not 0 < port <= 65535:
            continue
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def port_of(settings):
    try:
        port = int(settings.get("port") or DEFAULT_PORT)
    except (TypeError, ValueError):
        return DEFAULT_PORT
    return port if 0 < port <= 65535 else DEFAULT_PORT


def log_tail():
    try:
        with open(log_path(), "rb") as file:
            data = file.read()[-800:]
        lines = [line.strip() for line in data.decode("utf-8", "replace").splitlines() if line.strip()]
        return " ".join(lines[-3:])[:300]
    except OSError:
        return ""


def start_server(binary, model_path, port, alias, context):
    log_file = log_path()
    os.makedirs(os.path.dirname(log_file), exist_ok=True)
    argv = [binary, "-m", model_path, "--host", "127.0.0.1", "--port", str(port), "-c", str(context)]
    if alias:
        argv += ["--alias", alias]
    options = {
        "cwd": os.path.dirname(os.path.abspath(binary)),
        "stdin": subprocess.DEVNULL,
        "stdout": None,
        "stderr": subprocess.STDOUT,
    }
    if os.name == "nt":
        options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        log = open(log_file, "ab")
    except OSError as err:
        raise LocalError("could not open the server log: " + str(err))
    try:
        options["stdout"] = log
        proc = subprocess.Popen(argv, **options)
    except OSError as err:
        raise LocalError("could not start llama-server: " + str(err))
    finally:
        log.close()
    return proc


def wait_ready(port, proc=None, timeout=START_TIMEOUT):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if healthy(port):
            return True
        if proc is not None and proc.poll() is not None:
            tail = log_tail()
            raise LocalError("llama-server exited early." + (" " + tail if tail else ""))
        time.sleep(0.5)
    raise LocalError("the model did not load in " + str(timeout) + " seconds.")


def kill_proc(proc):
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
    except OSError:
        pass


def launch(binary, model_path, port, alias, context):
    proc = start_server(binary, model_path, port, alias, context)
    print(theme.MUTED + "Waiting for the model to load..." + theme.RESET, flush=True)
    try:
        wait_ready(port, proc, START_TIMEOUT)
    except (LocalError, KeyboardInterrupt):
        kill_proc(proc)
        raise
    return proc


def pid_is_server(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if os.name == "nt":
        try:
            done = subprocess.run(
                ["tasklist", "/FI", "PID eq " + str(pid), "/FO", "CSV", "/NH"],
                capture_output=True, text=True, timeout=10,
            )
        except (OSError, subprocess.SubprocessError):
            return False
        return "llama" in (done.stdout or "").lower()
    try:
        with open("/proc/" + str(pid) + "/cmdline", "rb") as file:
            if b"llama" in file.read().lower():
                return True
    except OSError:
        pass
    try:
        done = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return "llama" in (done.stdout or "").lower()


def stop_pid(pid):
    if not pid_is_server(pid):
        return False
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if os.name == "nt":
        try:
            done = subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, timeout=10)
            return done.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False
    try:
        os.kill(pid, signal.SIGTERM)
        return True
    except OSError:
        return False
