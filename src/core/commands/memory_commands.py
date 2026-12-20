# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

from ...ui import theme
from ..app import memory


def run(args):
    text = args.strip()
    lower = text.lower()
    if not text or lower in ("show", "list"):
        content = memory.read()
        if not content:
            print(theme.MUTED + "No memory notes yet." + theme.RESET)
        else:
            print(theme.MUTED + content + theme.RESET)
        print(theme.DIM + "Use /memory add <text> to save a note for every project." + theme.RESET)
        print()
        return
    if lower == "add" or lower.startswith("add "):
        parts = text.split(None, 1)
        note = " ".join(parts[1].split()) if len(parts) > 1 else ""
        if not note:
            print(theme.MUTED + "Usage: /memory add <text>" + theme.RESET)
            print()
            return
        try:
            line = memory.add(note)
        except OSError as err:
            print(theme.MUTED + "Could not save memory: " + str(err) + theme.RESET)
        else:
            print(theme.MUTED + "Saved to memory: " + theme.WHITE + line + theme.RESET)
        print()
        return
    print(theme.MUTED + "Usage: /memory [add <text>]" + theme.RESET)
    print()
