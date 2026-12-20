# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import os

from . import config


def memory_path():
    return os.path.join(os.path.dirname(config.path()), "memory.md")


def read():
    try:
        with open(memory_path(), encoding="utf-8", errors="replace") as file:
            return file.read().strip()
    except OSError:
        return ""


def add(note):
    target = memory_path()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    existing = read()
    line = "- " + note
    with open(target, "w", encoding="utf-8", newline="\n") as file:
        file.write((existing + "\n" if existing else "") + line + "\n")
    return line
