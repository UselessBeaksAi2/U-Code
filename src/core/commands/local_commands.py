# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import os
import re
import shutil
import sys

from ...ui import theme
from ..app import config
from ..local import hf as local_hf, runtime as local_runtime, system as local_system
from ..local.hf import LocalError

PAGE_SIZE = 8
FILE_PAGE_SIZE = 10
USAGE = "Type a number to pick a model, s <words> to search, n/p for pages, q to quit."


def _show(lines):
    print("\n".join(theme.MUTED + line + theme.RESET for line in lines))
    print()


def _ask(label):
    try:
        return input(theme.WHITE + label + theme.RESET).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return None


def _progress(filename):
    def show(done, total):
        text = "  Downloading " + filename + ": " + local_system.size(done)
        if total:
            text += " / " + local_system.size(total) + " (" + str(int(done * 100 / total)) + "%)"
        sys.stdout.write("\r" + theme.MUTED + text[:100].ljust(80) + theme.RESET)
        sys.stdout.flush()
    return show


def models_dir():
    override = os.environ.get("UCODE_MODEL_DIR")
    if override:
        return override
    return os.path.join(os.path.expanduser("~"), "ucode", "models")


def _safe_part(text):
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("._")
    return cleaned or "model"


def _repo_dir(repo):
    parts = [_safe_part(part) for part in repo.split("/") if part]
    return os.path.join(models_dir(), *parts)


def _safe_relpath(name):
    parts = []
    for chunk in str(name).replace("\\", "/").split("/"):
        chunk = chunk.strip()
        if not chunk or chunk in (".", ".."):
            continue
        parts.append(_safe_part(chunk))
    return os.path.join(*parts) if parts else "model.gguf"


def _check_space(folder, needed):
    probe = os.path.abspath(folder)
    while probe and not os.path.exists(probe):
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    try:
        free = shutil.disk_usage(probe or ".").free
    except OSError:
        return
    if needed and free < needed + 200 * 1024 * 1024:
        raise LocalError("not enough disk space: need " + local_system.size(needed) + ", free " + local_system.size(free) + ".")


def _ram_warning(needed, memory):
    if not needed or not isinstance(memory, dict):
        return ""
    total = int(memory.get("total") or 0)
    if total and needed * 1.15 > total:
        return "Warning: this model needs about " + local_system.size(needed) + " of memory, more than your system RAM (" + local_system.size(total) + "). It may be slow or fail."
    return ""


def _remove_file(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _download_parts(repo, parts, folder):
    targets = []
    missing = []
    for part in parts:
        name = str(part.get("name") or "")
        try:
            expected = int(part.get("size") or 0)
        except (TypeError, ValueError):
            expected = 0
        target = os.path.join(folder, _safe_relpath(name))
        if os.path.isfile(target) and (not expected or os.path.getsize(target) == expected):
            targets.append(target)
            continue
        missing.append((name, target, expected))
    if not missing:
        _show(["Already downloaded: " + folder])
        return targets
    _check_space(folder, sum(expected for _, _, expected in missing))
    for name, target, expected in missing:
        label = local_system.size(expected) if expected else "unknown size"
        _show(["Downloading " + name + " (" + label + ") from " + repo + "..."])
        try:
            local_hf.download(local_hf.resolve_url(repo, name), target, _progress(name))
        finally:
            print()
        actual = os.path.getsize(target) if os.path.isfile(target) else -1
        if expected and actual != expected:
            _remove_file(target)
            raise LocalError("downloaded file size does not match for " + name + ".")
        targets.append(target)
    return targets


def _sync_provider(data, settings):
    installed = data.get("providers")
    if not isinstance(installed, dict):
        installed = {}
        data["providers"] = installed
    alias = settings.get("alias") or os.path.splitext(str(settings.get("file") or "local"))[0] or "local-model"
    installed["local"] = {
        "name": "Local (llama.cpp)",
        "api_key": "",
        "model": alias,
        "base_url": "http://127.0.0.1:" + str(settings.get("port")) + "/v1",
    }


def _model_bytes(settings, path):
    names = settings.get("parts") if isinstance(settings.get("parts"), list) else []
    repo = settings.get("repo")
    base = _repo_dir(str(repo)) if isinstance(repo, str) and repo else os.path.dirname(path)
    total = 0
    for name in names:
        part = os.path.join(base, _safe_relpath(name))
        if os.path.isfile(part):
            total += os.path.getsize(part)
    if not total and os.path.isfile(path):
        total = os.path.getsize(path)
    return total


def _context_for(settings):
    path = str(settings.get("model_path") or "")
    info = local_hf.gguf_info(path) if os.path.isfile(path) else {}
    total = _model_bytes(settings, path)
    if info:
        return local_system.auto_context(info, total, local_system.memory_info())
    try:
        value = int(settings.get("context") or 0)
    except (TypeError, ValueError):
        value = 0
    if value > 0:
        return value
    return local_system.auto_context({}, total, local_system.memory_info())


def setup(repo, filename, size=0, parts=None):
    data = config.load()
    parts = list(parts) if parts else [{"name": filename, "size": size}]
    total = sum(int(part.get("size") or 0) for part in parts)
    memory = local_system.memory_info()
    warning = _ram_warning(total, memory)
    if warning:
        _show([warning])
    folder = _repo_dir(repo)
    targets = _download_parts(repo, parts, folder)
    first = targets[0]
    if not total:
        total = sum(os.path.getsize(path) for path in targets if os.path.isfile(path))
    info = local_hf.gguf_info(first)
    context = local_system.auto_context(info, total, memory)
    binary = local_runtime.find_binary(data)
    variant = "saved"
    if not binary:
        asset = local_runtime.runtime_asset()
        variant = asset["variant"]
        _show(["llama.cpp runtime not found. Downloading " + asset["label"] + " (" + local_system.size(asset["size"]) + ")..."])
        binary = local_runtime.install_runtime(asset, _progress(asset["name"]))
    _stop_saved(data)
    previous = data.get("active_provider")
    installed = data.get("providers") if isinstance(data.get("providers"), dict) else {}
    saved = data.get("local")
    port = local_runtime.free_port(local_runtime.port_of(saved) if isinstance(saved, dict) and saved.get("port") else 0)
    alias = os.path.splitext(os.path.basename(filename))[0] or "local-model"
    _show(["Starting llama-server on 127.0.0.1:" + str(port) + "..."])
    try:
        proc = local_runtime.launch(binary, first, port, alias, context)
    except LocalError:
        if variant != "vulkan":
            raise
        _show(["The GPU runtime did not start. Falling back to the CPU runtime..."])
        asset = local_runtime.runtime_asset("cpu")
        _show(["Downloading " + asset["label"] + " (" + local_system.size(asset["size"]) + ")..."])
        variant = asset["variant"]
        binary = local_runtime.install_runtime(asset, _progress(asset["name"]))
        proc = local_runtime.launch(binary, first, port, alias, context)
    if previous and previous != "local" and previous in installed and not data.get("fallback_provider"):
        data["fallback_provider"] = previous
    settings = {
        "repo": repo,
        "file": filename,
        "parts": [str(part.get("name") or "") for part in parts],
        "model_path": first,
        "alias": alias,
        "binary": binary,
        "port": port,
        "pid": proc.pid,
        "context": context,
    }
    data["local"] = settings
    _sync_provider(data, settings)
    data["active_provider"] = "local"
    try:
        config.save(data)
    except OSError as err:
        local_runtime.kill_proc(proc)
        raise LocalError("could not save config: " + str(err))
    _show([
        "Local model is ready and set as the active provider.",
        "  model:   " + alias,
        "  repo:    " + repo,
        "  context: " + str(context),
        "  server:  http://127.0.0.1:" + str(port) + "/v1",
    ])
    return settings


def _stop_saved(data):
    settings = data.get("local") if isinstance(data, dict) else None
    if not isinstance(settings, dict) or not settings.get("pid"):
        return "none"
    pid = settings["pid"]
    if not local_runtime.pid_is_server(pid):
        settings["pid"] = None
        return "none"
    if local_runtime.stop_pid(pid):
        settings["pid"] = None
        return "stopped"
    return "failed"


def ensure_running():
    data = config.load()
    if data.get("active_provider") != "local":
        return False
    settings = data.get("local")
    if not isinstance(settings, dict) or not settings.get("model_path") or not settings.get("port"):
        return False
    port = local_runtime.port_of(settings)
    if local_runtime.healthy(port):
        _sync_provider(data, settings)
        return True
    path = str(settings.get("model_path"))
    if not os.path.isfile(path):
        _show(["Local model file not found: " + path + ". Run /local to download one."])
        return False
    binary = local_runtime.find_binary(data)
    if not binary:
        _show(["llama-server was not found. Run /local to set up the local model again."])
        return False
    print(theme.MUTED + "Starting local model server..." + theme.RESET, flush=True)
    try:
        proc = local_runtime.launch(binary, path, port, settings.get("alias"), _context_for(settings))
    except LocalError as err:
        _show(["Local model server did not start: " + str(err)])
        return False
    settings["pid"] = proc.pid
    settings["binary"] = binary
    _sync_provider(data, settings)
    try:
        config.save(data)
    except OSError:
        pass
    return True


def _entry_label(item):
    label = local_system.size(item["size"]) if item["size"] else "size unknown"
    if len(item.get("parts") or []) > 1:
        label += ", " + str(len(item["parts"])) + " parts"
    return label


def _pick_file(repo):
    try:
        files = local_hf.group_files(local_hf.hf_files(repo))
    except LocalError as err:
        _show(["Could not load files for " + repo + ": " + str(err)])
        return False
    if not files:
        _show([repo + " has no GGUF files to download. Try another model."])
        return False
    page = 0
    while True:
        pages = max((len(files) + FILE_PAGE_SIZE - 1) // FILE_PAGE_SIZE, 1)
        page = min(page, pages - 1)
        lines = ["Files in " + repo + " (" + str(len(files)) + "): page " + str(page + 1) + "/" + str(pages)]
        chunk = files[page * FILE_PAGE_SIZE:(page + 1) * FILE_PAGE_SIZE]
        for index, item in enumerate(chunk, start=1):
            mark = "  (recommended)" if "q4_k_m" in item["name"].lower() else ""
            lines.append("  " + str(index).rjust(2) + ". " + item["name"] + "  (" + _entry_label(item) + ")" + mark)
        lines.append("Type a number to download, n/p for pages, q to go back.")
        _show(lines)
        answer = _ask("File > ")
        if answer is None:
            return False
        choice = answer.strip().lower()
        if choice in ("q", "quit", "exit", ""):
            return False
        if choice in ("n", "next"):
            page = min(page + 1, pages - 1)
        elif choice in ("p", "prev", "back"):
            page = max(page - 1, 0)
        elif choice.isdigit():
            number = int(choice)
            if not 1 <= number <= len(chunk):
                _show(["Pick a number from 1 to " + str(len(chunk)) + "."])
                continue
            item = chunk[number - 1]
            warning = _ram_warning(item["size"], local_system.memory_info())
            if warning:
                _show([warning])
            confirm = _ask("Download " + item["name"] + " (" + _entry_label(item) + ")? (y/N): ")
            if confirm is None or confirm.strip().lower() not in ("y", "yes"):
                continue
            try:
                setup(repo, item["name"], item["size"], item["parts"])
            except LocalError as err:
                _show(["Setup failed: " + str(err)])
                return False
            return True
        else:
            _show(["Unknown choice."])


def _browse(query):
    current = query
    while True:
        try:
            items = local_hf.hf_search(current)
        except LocalError as err:
            _show(["Could not search Hugging Face: " + str(err)])
            return
        if not items:
            _show(['No GGUF models found' + (' for "' + current + '"' if current else "") + "."])
            return
        page = 0
        browsing = True
        while browsing:
            pages = max((len(items) + PAGE_SIZE - 1) // PAGE_SIZE, 1)
            page = min(page, pages - 1)
            if current:
                head = 'Hugging Face GGUF models for "' + current + '": page ' + str(page + 1) + "/" + str(pages) + " (" + str(len(items)) + " models)"
            else:
                head = "Hugging Face popular GGUF models: page " + str(page + 1) + "/" + str(pages) + " (" + str(len(items)) + " models)"
            lines = [head]
            chunk = items[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]
            for index, item in enumerate(chunk, start=1):
                lines.append("  " + str(index).rjust(2) + ". " + item["id"] + "  (" + local_system.count(item["downloads"]) + " downloads, " + local_system.count(item["likes"]) + " likes)")
            lines.append(USAGE)
            _show(lines)
            answer = _ask("Model > ")
            if answer is None:
                return
            choice = answer.strip()
            lower = choice.lower()
            if lower in ("q", "quit", "exit", ""):
                return
            if lower in ("n", "next"):
                page = min(page + 1, pages - 1)
            elif lower in ("p", "prev", "back"):
                page = max(page - 1, 0)
            elif lower.startswith(("s ", "search ", "find ")):
                current = choice.split(None, 1)[1].strip()
                browsing = False
            elif lower in ("all", "top"):
                current = ""
                browsing = False
            elif lower.isdigit():
                number = int(lower)
                if not 1 <= number <= len(chunk):
                    _show(["Pick a number from 1 to " + str(len(chunk)) + "."])
                    continue
                if _pick_file(chunk[number - 1]["id"]):
                    return
            else:
                _show(["Unknown choice."])


def _status(data):
    settings = data.get("local")
    if not isinstance(settings, dict) or not settings.get("model_path"):
        _show(["No local model is set up. Type /local to search Hugging Face."])
        return
    port = settings.get("port")
    running = bool(port) and local_runtime.healthy(port)
    active = data.get("active_provider") == "local"
    _show([
        "Local model: " + str(settings.get("alias") or os.path.basename(str(settings.get("model_path")))),
        "  repo:    " + str(settings.get("repo") or "unknown"),
        "  file:    " + str(settings.get("model_path")),
        "  context: " + str(_context_for(settings)),
        "  server:  http://127.0.0.1:" + str(port) + "/v1 (" + ("running" if running else "stopped") + ")",
        "  active:  " + ("yes" if active else "no"),
    ])


def _start(data):
    settings = data.get("local")
    if not isinstance(settings, dict) or not settings.get("model_path"):
        _show(["No local model is set up. Type /local to search Hugging Face."])
        return
    port = local_runtime.port_of(settings)
    if local_runtime.healthy(port):
        _show(["Local server is already running at http://127.0.0.1:" + str(port) + "/v1."])
        return
    path = str(settings.get("model_path"))
    if not os.path.isfile(path):
        _show(["Local model file not found: " + path])
        return
    binary = local_runtime.find_binary(data)
    if not binary:
        _show(["llama-server was not found. Run /local to set up a local model again."])
        return
    print(theme.MUTED + "Starting local model server..." + theme.RESET, flush=True)
    try:
        proc = local_runtime.launch(binary, path, port, settings.get("alias"), _context_for(settings))
    except LocalError as err:
        _show(["Could not start the local model: " + str(err)])
        return
    settings["pid"] = proc.pid
    settings["binary"] = binary
    _sync_provider(data, settings)
    try:
        config.save(data)
    except OSError:
        pass
    _show(["Local model server started at http://127.0.0.1:" + str(port) + "/v1."])


def _stop(data):
    result = _stop_saved(data)
    try:
        config.save(data)
    except OSError:
        pass
    if result == "stopped":
        _show(["Stopped the local model server."])
    elif result == "failed":
        _show(["Could not stop the local model server. Stop it manually."])
    else:
        _show(["No local model server is running."])


def run(args):
    text = args.strip()
    lower = text.lower()
    if lower == "status":
        _status(config.load())
    elif lower == "start":
        _start(config.load())
    elif lower == "stop":
        _stop(config.load())
    elif lower.startswith(("search ", "find ")):
        _browse(text.split(None, 1)[1].strip())
    elif lower in ("", "search", "find"):
        _browse("")
    else:
        _browse(text)
