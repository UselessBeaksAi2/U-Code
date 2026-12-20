# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

from ...ui import theme
from ..runtime import polish


def _usage():
    print(theme.MUTED + "Usage: /polish [on|off|passes 1-5|now]" + theme.RESET)
    print()


def _plural(count):
    return " pass" if count == 1 else " passes"


def run(args):
    parts = args.strip().lower().split()
    if not parts:
        state = "on" if polish.is_enabled() else "off"
        count = polish.passes()
        print(theme.MUTED + "Polish passes after a build: " + theme.WHITE + state + " (" + str(count) + _plural(count) + ")" + theme.RESET)
        print(theme.DIM + "U-Code tests its work and improves it in " + str(count) + _plural(count) + " after a build. Use /polish on, /polish off, /polish passes 1-5, or /polish now." + theme.RESET)
        print()
        return
    if len(parts) == 1 and parts[0] in ("on", "off"):
        try:
            polish.set_enabled(parts[0] == "on")
        except OSError as err:
            print(theme.MUTED + "Could not save config: " + str(err) + theme.RESET)
            print()
            return
        print(theme.MUTED + "Polish passes: " + theme.WHITE + parts[0] + theme.RESET)
        print()
        return
    if len(parts) == 2 and parts[0] == "passes":
        try:
            count = int(parts[1])
            polish.set_passes(count)
        except ValueError:
            _usage()
            return
        except OSError as err:
            print(theme.MUTED + "Could not save config: " + str(err) + theme.RESET)
            print()
            return
        print(theme.MUTED + "Polish passes per build: " + theme.WHITE + str(count) + theme.RESET)
        print()
        return
    _usage()
