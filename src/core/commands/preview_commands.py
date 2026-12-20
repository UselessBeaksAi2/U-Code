# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import os
import pathlib

from ...ui import theme
from ..runtime import preview, screenshot


def run(args):
    choice = args.strip()
    if choice.lower() in ("stop", "off"):
        if preview.stop():
            print(theme.MUTED + "Preview server stopped." + theme.RESET)
        else:
            print(theme.MUTED + "No preview server is running." + theme.RESET)
        print()
        return
    if choice.lower() == "shots":
        target = screenshot.last_gallery()
        if not target:
            print(theme.MUTED + "No screenshots yet. Run a site build or /polish now first." + theme.RESET)
            print()
            return
        opened = preview.open_browser(pathlib.Path(target).resolve().as_uri())
        print(theme.MUTED + "Screenshots: " + theme.WHITE + target + theme.RESET)
        if not opened:
            print(theme.MUTED + "Could not open a browser. Open the file above yourself." + theme.RESET)
        print()
        return
    try:
        info = preview.start(os.getcwd(), choice or None)
    except preview.PreviewError as err:
        print(theme.MUTED + str(err) + theme.RESET)
        print()
        return
    opened = preview.open_browser(info["url"])
    print(theme.MUTED + "Preview server: " + theme.WHITE + info["url"] + theme.RESET)
    print(theme.DIM + "Serving " + info["folder"] + ". Use /preview stop to stop it." + theme.RESET)
    if not opened:
        print(theme.MUTED + "Could not open a browser. Open the URL above yourself." + theme.RESET)
    print()
