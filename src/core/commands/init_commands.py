# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import os

from ...ui import theme
from ..app import config, projects
from ..runtime import chat

SKIP_DIRS = {".git", ".ucode", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".next"}
MAX_FILES = 300
SYSTEM = (
    "You write a short project guide file called UCODE.md for a coding agent. "
    "Reply with the markdown file only, no code fences. Include: what the project is, "
    "how to run and test it, key folders, code style, and rules an agent must follow. "
    "Keep it under 80 lines. Only state facts you can see in the file list and README."
)


def _files(root):
    found = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(name for name in dirs if name not in SKIP_DIRS)
        for name in sorted(files):
            found.append(os.path.relpath(os.path.join(folder, name), root).replace("\\", "/"))
            if len(found) >= MAX_FILES:
                return found
    return found


def _clean(text):
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _read_readme(root):
    for name in ("README.md", "README.txt", "readme.md"):
        target = os.path.join(root, name)
        if os.path.isfile(target):
            try:
                with open(target, encoding="utf-8", errors="replace") as file:
                    return name, file.read()[:4000]
            except OSError:
                return "", ""
    return "", ""


def run(args, start=None):
    project = projects.current(start)
    if not project:
        print(theme.MUTED + "No project here. Use /create <name> or /cd into a project first." + theme.RESET)
        print()
        return
    root = project[0]
    target = os.path.join(root, "UCODE.md")
    if os.path.exists(target):
        print(theme.MUTED + "UCODE.md already exists in this project. Edit it by hand or delete it and run /init again." + theme.RESET)
        print()
        return
    files = _files(root)
    readme_name, readme = _read_readme(root)
    details = "Project folder: " + root + "\nFiles:\n" + "\n".join(files)
    if readme_name:
        details += "\n\n" + readme_name + ":\n" + readme
    messages = [{"role": "user", "content": "Write UCODE.md for this project.\n\n" + details}]
    try:
        reply = chat._complete(chat._candidates(config.load()), SYSTEM, messages)
    except chat.ChatError as err:
        print(theme.MUTED + "Init failed: " + str(err) + theme.RESET)
        print()
        return
    content = _clean(reply)
    if not content:
        print(theme.MUTED + "Init failed: the model returned an empty file." + theme.RESET)
        print()
        return
    try:
        with open(target, "w", encoding="utf-8", newline="\n") as file:
            file.write(content + "\n")
    except OSError as err:
        print(theme.MUTED + "Could not write UCODE.md: " + str(err) + theme.RESET)
        print()
        return
    print(theme.MUTED + "Wrote " + theme.WHITE + target + theme.MUTED + ". The agent loads it on every run." + theme.RESET)
    print()
