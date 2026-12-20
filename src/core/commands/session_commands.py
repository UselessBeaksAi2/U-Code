# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import json
import os
import re
import time
import uuid

from ...ui import theme
from ..app import config
from ..runtime import undo

MAX_LISTED = 20
ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


class Action:
    def __init__(self, kind, session=None):
        self.kind = kind
        self.session = session


def sessions_dir():
    return os.path.join(os.path.dirname(config.path()), "sessions")


def _show(lines):
    print("\n".join(theme.MUTED + line + theme.RESET for line in lines))
    print()


def _ask(label):
    try:
        return input(theme.WHITE + label + theme.RESET).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return None


def _norm_cwd(cwd):
    try:
        return os.path.normcase(os.path.abspath(str(cwd)))
    except (TypeError, ValueError):
        return ""


def _updated(session):
    try:
        return float(session.get("updated") or 0)
    except (TypeError, ValueError):
        return 0


def _stamp(session):
    updated = _updated(session)
    if updated <= 0:
        return "unknown time"
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(updated))


def _path(session_id):
    if not isinstance(session_id, str) or not ID_RE.match(session_id):
        return None
    return os.path.join(sessions_dir(), session_id + ".json")


def _title(history):
    for message in history or []:
        if isinstance(message, dict) and message.get("role") == "user" and isinstance(message.get("content"), str):
            text = message["content"].strip()
            if not text or text.startswith("Summary of the earlier conversation:"):
                continue
            line = text.splitlines()[0].strip()
            if len(line) > 60:
                line = line[:57] + "..."
            return line
    return ""


def create(cwd=None):
    return {
        "id": time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6],
        "title": "",
        "cwd": os.path.abspath(cwd or os.getcwd()),
        "updated": 0,
        "history": [],
        "chat_mode": False,
        "build_mode": "build",
        "plan_pending": False,
    }


def save(session, history, chat_mode=False, build_mode="build", plan_pending=False, cwd=None):
    target = _path(session.get("id") if isinstance(session, dict) else None)
    if target is None:
        raise ValueError("bad session id")
    clean = []
    for message in history or []:
        if isinstance(message, dict) and isinstance(message.get("role"), str) and isinstance(message.get("content"), str):
            clean.append({"role": message["role"], "content": message["content"]})
    title = str(session.get("title") or "").strip() or _title(clean)
    session.update({
        "title": title,
        "cwd": os.path.abspath(cwd or session.get("cwd") or os.getcwd()),
        "updated": time.time(),
        "history": clean,
        "chat_mode": bool(chat_mode),
        "build_mode": build_mode if build_mode in ("plan", "build") else "build",
        "plan_pending": bool(plan_pending),
    })
    os.makedirs(sessions_dir(), exist_ok=True)
    temp = target + ".tmp"
    with open(temp, "w", encoding="utf-8") as file:
        json.dump(session, file, ensure_ascii=False)
    os.replace(temp, target)
    if os.name != "nt":
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
    return session


def load(session_id):
    target = _path(session_id)
    if target is None:
        return None
    try:
        with open(target, encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("id"), str) or not isinstance(data.get("history"), list):
        return None
    if not isinstance(data.get("cwd"), str):
        return None
    data.setdefault("title", "")
    data.setdefault("updated", 0)
    data.setdefault("chat_mode", False)
    data.setdefault("build_mode", "build")
    data.setdefault("plan_pending", False)
    return data


def list_sessions(cwd=None):
    try:
        names = os.listdir(sessions_dir())
    except OSError:
        return []
    wanted = _norm_cwd(cwd) if cwd is not None else None
    items = []
    for name in names:
        if not name.endswith(".json"):
            continue
        data = load(name[:-5])
        if data is None:
            continue
        if wanted is not None and _norm_cwd(data.get("cwd")) != wanted:
            continue
        items.append(data)
    items.sort(key=_updated, reverse=True)
    return items


def latest(cwd=None):
    items = list_sessions(cwd)
    return items[0] if items else None


def delete(session_id):
    target = _path(session_id)
    if target is None:
        return False
    try:
        os.remove(target)
    except OSError:
        return False
    undo.drop_session(session_id)
    return True


def _panel(sessions):
    shown = sessions[:MAX_LISTED]
    lines = ["Saved sessions for " + os.getcwd() + ":"]
    for index, item in enumerate(shown, start=1):
        title = item.get("title") or "New session"
        messages = str(len(item.get("history") or [])) + " messages"
        lines.append("  " + str(index).rjust(2) + ". " + _stamp(item).ljust(16) + "  " + title + "  (" + messages + ")")
    if len(sessions) > len(shown):
        lines.append("  ... and " + str(len(sessions) - len(shown)) + " older sessions")
    lines.append("Type a number to open, new for a fresh session, delete <n> to remove, q to quit.")
    return lines


def run(args="", cwd=None):
    folder = os.path.abspath(cwd or os.getcwd())
    text = (args or "").strip()
    if text.lower() == "new":
        return Action("new")
    while True:
        sessions = list_sessions(folder)
        if not sessions:
            _show(["No saved sessions for this folder."])
            return None
        _show(_panel(sessions))
        if text:
            answer = text
            text = ""
        else:
            answer = _ask("Session > ")
        if answer is None:
            return None
        choice = answer.strip().lower()
        if choice in ("", "q", "quit", "exit"):
            return None
        if choice == "new":
            return Action("new")
        if choice.startswith(("delete ", "d ")):
            parts = choice.split()
            if len(parts) == 2 and parts[1].isdigit():
                index = int(parts[1])
                if 1 <= index <= min(len(sessions), MAX_LISTED):
                    item = sessions[index - 1]
                    if delete(item["id"]):
                        _show(["Deleted session: " + (item.get("title") or "New session")])
                    else:
                        _show(["Could not delete that session."])
                    continue
            _show(["Usage: delete <session number>"])
            continue
        if choice.isdigit():
            index = int(choice)
            if 1 <= index <= min(len(sessions), MAX_LISTED):
                item = load(sessions[index - 1]["id"])
                if item is not None:
                    return Action("open", item)
            _show(["Pick a number from 1 to " + str(min(len(sessions), MAX_LISTED)) + "."])
            continue
        _show(["Unknown choice."])
