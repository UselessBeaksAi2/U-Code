# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

from ...ui import theme
from ..app import config


def run(args):
    data = config.load()
    current = data.get("theme") if data.get("theme") in theme.THEMES else theme.DEFAULT
    choice = args.strip().lower()
    if not choice:
        print(theme.MUTED + "Themes:" + theme.RESET)
        for name in theme.names():
            mark = "* " if name == current else "  "
            print(theme.MUTED + "  " + mark + theme.WHITE + name + theme.RESET)
        print(theme.DIM + "Use /theme <name> to change." + theme.RESET)
        print()
        return
    if choice not in theme.THEMES:
        print(theme.MUTED + 'Unknown theme "' + choice + '". Type /theme to see the list.' + theme.RESET)
        print()
        return
    data["theme"] = choice
    try:
        config.save(data)
    except OSError as err:
        print(theme.MUTED + "Could not save config: " + str(err) + theme.RESET)
    theme.use(choice)
    print(theme.MUTED + "Theme set to " + theme.WHITE + choice + theme.RESET)
    print()
