# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import difflib
import json
import os
import shutil
import uuid

from ..app import config

MAX_TURNS = 10
MAX_SNAPSHOT = 500 * 1024
MAX_DIFF_LINES = 400
_session = {"id": None}
_state = {"pending": None, "stack": []}


def undo_dir():
    return os.path.join(os.path.dirname(config.path()), "undo")


def short(path):
    try:
        rel = os.path.relpath(str(path), os.getcwd())
    except ValueError:
        return str(path)
    return rel if not rel.startswith("..") else str(path)


def _sid():
    return _session["id"] or "default"


def _session_dir():
    return os.path.join(undo_dir(), _sid())


def _stack_file():
    return os.path.join(_session_dir(), "stack.json")


def _drop(group):
    shutil.rmtree(os.path.join(_session_dir(), group.get("id", "")), ignore_errors=True)


def _drop_empty_session():
    folder = _session_dir()
    try:
        if os.path.isdir(folder) and not os.listdir(folder):
            os.rmdir(folder)
    except OSError:
        pass


def _save_stack():
    if not _state["stack"]:
        try:
            os.remove(_stack_file())
        except OSError:
            pass
        _drop_empty_session()
        return
    try:
        os.makedirs(_session_dir(), exist_ok=True)
        temp = _stack_file() + ".tmp"
        with open(temp, "w", encoding="utf-8") as file:
            json.dump(_state["stack"], file, ensure_ascii=False)
        os.replace(temp, _stack_file())
    except OSError:
        pass


def _load_stack():
    _state["stack"] = []
    try:
        with open(_stack_file(), encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, ValueError):
        return
    if not isinstance(data, list):
        return
    for item in data:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        if not isinstance(item.get("files"), dict) or not isinstance(item.get("order"), list):
            continue
        item.setdefault("root", os.getcwd())
        if not isinstance(item.get("skipped"), list):
            item["skipped"] = []
        _state["stack"].append(item)
    del _state["stack"][:-MAX_TURNS]


def use(session_id):
    if _state["pending"] is not None:
        finish()
    _session["id"] = session_id if isinstance(session_id, str) and session_id else None
    _load_stack()


def drop_session(session_id):
    if not isinstance(session_id, str) or not session_id or ".." in session_id:
        return
    if "/" in session_id or "\\" in session_id:
        return
    if _session["id"] == session_id:
        _state["pending"] = None
        _state["stack"] = []
    shutil.rmtree(os.path.join(undo_dir(), session_id), ignore_errors=True)


def _trim():
    while len(_state["stack"]) > MAX_TURNS:
        _drop(_state["stack"].pop(0))


def begin(root=None):
    if _state["pending"] is not None:
        finish()
    _state["pending"] = {
        "id": uuid.uuid4().hex[:12],
        "root": os.path.abspath(root or os.getcwd()),
        "files": {},
        "order": [],
        "skipped": [],
    }


def finish():
    group = _state["pending"]
    _state["pending"] = None
    if group and (group["files"] or group["skipped"]):
        _state["stack"].append(group)
        _trim()
        _save_stack()


def has_pending_changes():
    group = _state["pending"]
    return bool(group and (group["files"] or group["skipped"]))


def record(path):
    group = _state["pending"]
    if group is None:
        return False
    target = os.path.abspath(str(path))
    if target in group["files"] or target in group["skipped"]:
        return target in group["files"]
    if os.path.isfile(target):
        try:
            if os.path.getsize(target) > MAX_SNAPSHOT:
                group["skipped"].append(target)
                return False
            with open(target, "rb") as file:
                old = file.read()
        except OSError:
            return False
        folder = os.path.join(_session_dir(), group["id"])
        snapshot = os.path.join(folder, str(len(group["files"])) + "_" + os.path.basename(target))
        try:
            os.makedirs(folder, exist_ok=True)
            with open(snapshot, "wb") as file:
                file.write(old)
        except OSError:
            return False
        group["files"][target] = {"existed": True, "snapshot": snapshot}
    else:
        group["files"][target] = {"existed": False, "snapshot": None}
    group["order"].append(target)
    return True


def undo():
    if not _state["stack"]:
        return None
    group = _state["stack"].pop()
    restored = []
    removed = []
    errors = []
    for target in reversed(group["order"]):
        info = group["files"].get(target)
        if not info:
            continue
        try:
            if info["existed"]:
                with open(info["snapshot"], "rb") as file:
                    old = file.read()
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with open(target, "wb") as file:
                    file.write(old)
                restored.append(target)
            elif os.path.exists(target):
                os.remove(target)
                removed.append(target)
        except OSError as err:
            errors.append(str(err))
    _drop(group)
    _save_stack()
    return {"restored": restored, "removed": removed, "errors": errors, "skipped": group.get("skipped", [])}


def _originals():
    entries = {}
    for group in _state["stack"]:
        for target in group["order"]:
            info = group["files"].get(target)
            if info and target not in entries:
                entries[target] = info
    return entries


def diff():
    entries = _originals()
    if not entries:
        return ""
    chunks = []
    count = 0
    for target in sorted(entries):
        info = entries[target]
        old = b""
        if info["existed"]:
            try:
                with open(info["snapshot"], "rb") as file:
                    old = file.read()
            except OSError:
                continue
        try:
            with open(target, "rb") as file:
                new = file.read()
        except OSError:
            new = b""
        if old == new:
            continue
        name = short(target)
        old_lines = old.decode("utf-8", "replace").splitlines(keepends=True)
        new_lines = new.decode("utf-8", "replace").splitlines(keepends=True)
        body = list(difflib.unified_diff(old_lines, new_lines, fromfile="a/" + name, tofile="b/" + name))
        if not body:
            continue
        for line in body:
            if count >= MAX_DIFF_LINES:
                chunks.append("... (diff truncated)")
                return "\n".join(chunks).rstrip("\n")
            chunks.append(line.rstrip("\n"))
            count += 1
    return "\n".join(chunks)


def clear():
    group = _state["pending"]
    _state["pending"] = None
    sid = _session["id"] or "default"
    _session["id"] = None
    _state["stack"] = []
    shutil.rmtree(os.path.join(undo_dir(), sid), ignore_errors=True)
